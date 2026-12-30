def test_a_checkout_reports_its_commit():
    import subprocess
    from gwt_apply import version
    head = subprocess.run(["git", "-C", "gwt_apply", "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    got = version()
    assert got.startswith("0+checkout")
    if head:  # en un clon con git, el commit va en la cadena
        assert got.endswith("+g" + head), got
