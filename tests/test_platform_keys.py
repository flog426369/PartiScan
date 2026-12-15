"""Screenshot shortcut shown according to the system (Home screen, menus, messages)."""
from partiscan import i18n
from partiscan.platform_keys import for_os, screenshot_keys


def test_keys_per_system():
    assert screenshot_keys("win32") == ["Win", "Maj", "S"]
    assert screenshot_keys("darwin") == ["Ctrl", "Maj", "Cmd", "4"]
    assert screenshot_keys("linux") == ["Impr. écran"]


def test_texts_adapted_and_translated():
    t = "Ouvrez un PDF ou des images, ou collez une capture d'écran (Win+Maj+S)."
    assert for_os(t, "win32") == t
    mac = for_os(t, "darwin")
    assert "Cmd+4" in mac and "Win" not in mac
    saved = i18n.LANG[0]
    try:
        for lang in ("en", "de", "es"):
            i18n._load(lang)
            i18n.LANG[0] = lang
            for osk in ("darwin", "linux"):
                assert i18n.tr(for_os(t, osk)) != for_os(t, osk), (lang, osk)
    finally:
        i18n._load(saved)
        i18n.LANG[0] = saved
