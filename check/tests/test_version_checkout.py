def test_the_check_tool_reports_the_commit_of_its_checkout():
    import subprocess
    from gwt_check import version
    head = subprocess.run(["git", "-C", "gwt_check", "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    got = version()
    assert got.startswith("0+checkout")
    if head:
        assert got.endswith("+g" + head), got
