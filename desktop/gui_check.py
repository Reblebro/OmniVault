import os, tempfile
from pathlib import Path
from gi.repository import Gio
from omnivault import Gtk, Window, IDLE_LIMIT_NS, SUSPEND_GAP_NS
with tempfile.TemporaryDirectory() as t:
    os.environ["OMNIVAULT_DATA"] = t
    app = Gtk.Application(application_id="org.omnivareth.OmniVault.Check", flags=Gio.ApplicationFlags.NON_UNIQUE)
    assert app.register()
    w = Window(app)
    text = "spare plank amber kettle velvet driftwood"
    w.master.set_text(text)
    w.confirm.set_text(text)
    w.start(True)
    assert w.vault and w.vault.db is not None
    w.title_field.set_text("Workshop test")
    w.user_field.set_text("lab@example.invalid")
    w.generate_password()
    p = w.password.get_text()
    assert len(p) == 32
    w.save()
    assert w.password.get_text() == ""
    assert p.encode() not in (Path(t) / "OmniVault.kdbx").read_bytes()
    w.lock()
    assert w.vault is None
    w.master.set_text(text)
    w.start(False)
    w.select_entry(None, w.rows.get_first_child())
    assert w.password.get_text() == p
    w.lock()
    assert w.password.get_text() == ""
    w.master.set_text(text)
    w.start(False)
    w.make_backup()
    assert w.banner.get_text().startswith("Verified encrypted backup:")
    before = (Path(t) / "OmniVault.kdbx").read_bytes()
    w.lock()
    w.master.set_text(text)
    w.restore()
    assert w.banner.get_text().startswith("Restored separately.")
    w.master.set_text(text)
    w.start(False, True)
    w.select_entry(None, w.rows.get_first_child())
    assert w.password.get_text() == p
    assert not w.password.get_editable()
    w.lock()
    assert (Path(t) / "OmniVault.kdbx").read_bytes() == before
    w.master.set_text(text)
    w.start(False)
    w.last_input -= IDLE_LIMIT_NS
    w.touch()
    assert w.vault is None
    w.master.set_text(text)
    w.start(False)
    w.sleep_mark -= SUSPEND_GAP_NS
    w.check_idle()
    assert w.vault is None
    print("GTK create, generate, save, backup, recovery, and idle/suspend lock passed.")
