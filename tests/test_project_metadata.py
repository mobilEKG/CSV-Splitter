from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_readme_keeps_primary_positioning_and_download_cta():
    # Keep the shared default README English for both the CNB primary and the GitHub backup.
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert readme.startswith("# CSV Splitter: Open Source Large CSV File Splitter for Windows, macOS, and Linux")
    assert "Download the latest release for Windows, macOS, or Linux from CNB" in readme
    assert "1,048,576 rows" in readme
    assert "large CSV file" in readme
    assert "https://github.com/mobilEKG/CSV-Splitter" in readme
    assert "README.zh-CN.md" in readme
    assert "CSV_Splitter_macos.zip" in readme
    assert "CSV Splitter.app" in readme
    assert "CSV_Splitter_linux.zip" in readme
    assert "./CSV_Splitter_linux" in readme


def test_english_readme_alias_matches_current_release_documentation():
    readme = (ROOT / "README.en.md").read_text(encoding="utf-8")

    assert "CNB is the primary repository" in readme
    assert "CSV_Splitter_macos.zip" in readme
    assert "CSV_Splitter_linux.zip" in readme
    assert "scripts/package_linux.sh" in readme
    # README.en.md is a locale alias of README.md. Keep them identical so
    # they cannot drift apart.
    assert readme == (ROOT / "README.md").read_text(encoding="utf-8")


def test_readmes_document_limitations():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    chinese_readme = (ROOT / "README.zh-CN.md").read_text(encoding="utf-8")

    assert "## Limitations" in readme
    assert "UTF-8" in readme
    assert "Python 3.11" in readme
    assert "## 限制" in chinese_readme
    assert "Python 3.11" in chinese_readme


def test_chinese_readme_is_available_as_a_linked_translation():
    chinese_readme = (ROOT / "README.zh-CN.md").read_text(encoding="utf-8")

    assert chinese_readme.startswith("# CSV Splitter：适用于 Windows、macOS 和 Linux 的开源大文件 CSV 拆分工具")
    assert "README.md" in chinese_readme
    assert "https://github.com/mobilEKG/CSV-Splitter" in chinese_readme


def test_cnb_pipeline_covers_review_main_and_release_events():
    pipeline = (ROOT / ".cnb.yml").read_text(encoding="utf-8")

    assert "pull_request:" in pipeline
    assert "  push:" in pipeline
    assert "  tag_push:" in pipeline
    assert "cnbcool/attachments:latest" in pipeline
    assert "scripts/package_linux.sh" in pipeline
    assert "CSV_Splitter_macos.zip" in pipeline
    assert "CSV_Splitter_linux.zip" in pipeline
    assert "python:3.11-slim-bookworm" in pipeline
    assert "releases/download/${CNB_BRANCH}" in pipeline
    assert "Fetch cross platform packages" in pipeline
    assert "Timed out waiting for GitHub asset" in pipeline
    assert "CSV_Splitter_macos\"" not in pipeline


def test_github_release_workflow_builds_native_windows_and_macos_assets():
    workflow = (ROOT / ".github" / "workflows" / "build-release-assets.yml").read_text(
        encoding="utf-8"
    )

    assert "windows-2022" in workflow
    # macos-14 was retired by GitHub; the Apple Silicon job must use macos-15.
    assert "runs-on: macos-15" in workflow
    assert "runs-on: macos-14" not in workflow
    assert "scripts/package_macos.sh" in workflow
    assert "CSV_Splitter_windows.exe" in workflow
    assert "CSV_Splitter_macos.zip" in workflow
    # The Linux asset is built in Debian 12 to keep the glibc baseline.
    assert "python:3.11-slim-bookworm" in workflow
    assert "scripts/package_linux.sh" in workflow
    assert "release/CSV_Splitter_linux.zip" in workflow
    assert "gh release" in workflow


def test_macos_package_metadata_is_present():
    plist = (ROOT / "packaging" / "macos" / "Info.plist").read_text(encoding="utf-8")
    script = (ROOT / "scripts" / "package_macos.sh").read_text(encoding="utf-8")

    assert "CSV_Splitter" in plist
    assert "CFBundlePackageType" in plist
    assert "ditto -c -k" in script
    assert "chmod 755" in script


def test_linux_package_script_metadata_is_present():
    script = (ROOT / "scripts" / "package_linux.sh").read_text(encoding="utf-8")

    assert "Debian 12 glibc baseline" in script
    assert "--name CSV_Splitter_linux" in script
    assert "app_icon.png" in script
    assert "chmod 755" in script
    assert "zip -9 CSV_Splitter_linux.zip CSV_Splitter_linux" in script


def test_landing_page_has_search_and_social_metadata():
    html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")

    assert (
        "<title>CSV Splitter: Open Source Large CSV File Splitter for Windows, macOS, and Linux</title>"
        in html
    )
    assert (
        'name="description" content="Free open source app for Windows, macOS, and Linux for splitting large CSV, TXT, XML, and log files into smaller Excel-friendly parts with optional repeated headers."'
        in html
    )
    assert (
        'property="og:title" content="CSV Splitter: Open Source Large CSV File Splitter for Windows, macOS, and Linux"'
        in html
    )
    assert "https://cnb.cool/CodeAnt-2026/CSV-Splitter/-/releases/latest" in html
    assert "https://cnb.cool/CodeAnt-2026/CSV-Splitter" in html
    assert "Split files before Excel's 1,048,576-row limit gets in the way" in html


def test_release_workflow_is_hardened():
    workflow = (ROOT / ".github" / "workflows" / "build-release-assets.yml").read_text(
        encoding="utf-8"
    )
    import re

    # Write access only on the publish job.
    assert "permissions:\n  contents: read" in workflow
    assert workflow.count("contents: write") == 1
    # No workflow expression is expanded inside a shell script.
    for block in re.findall(r"run: \|\n((?:\s{10}.*\n)+)", workflow):
        assert "${{" not in block
    # Every action is pinned to a full commit SHA.
    for ref in re.findall(r"uses: \S+@(\S+)", workflow):
        assert re.fullmatch(r"[0-9a-f]{40}", ref), ref
