import os, tempfile
from pathlib import Path
from omnivault import Gtk, Gio, Window
with tempfile.TemporaryDirectory() as root:
    os.environ["OMNIVAULT_DATA"] = root
    app=Gtk.Application(application_id="org.omnivareth.Test", flags=Gio.ApplicationFlags.NON_UNIQUE)
    assert app.register()
    win=Window(app)
    assert win.creating and not win.has_recovered
    passphrase="fictitious violet harbor rope forest"
    win.master.set_text("short")
    win.confirm.emit("activate")
    assert "20" in win.banner.get_text()
    win.master.set_text(passphrase)
    win.master.emit("activate")
    assert not (Path(root)/"OmniVault.kdbx").exists()
    assert win.master.get_text() == passphrase
    win.confirm.set_text("mismatch")
    win.confirm.emit("activate")
    assert "match" in win.banner.get_text() and win.master.get_text() == passphrase
    win.confirm.set_text(passphrase)
    win.confirm.emit("activate")
    assert win.vault is not None and (Path(root)/"OmniVault.kdbx").exists()
    win.lock()
    assert not win.creating and not win.has_recovered and not win.confirm.get_parent()
    win.master.set_text("not the fixture passphrase")
    win.master.emit("activate")
    assert "didn’t unlock" in win.banner.get_text()
    win.master.set_text(passphrase)
    win.master.emit("activate")
    assert win.vault is not None
    win.lock()
    print("GTK first-run and Enter-key flow, mismatch, wrong-key feedback and reopening passed.")
