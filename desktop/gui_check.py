import os, tempfile
from pathlib import Path
from gi.repository import Gio
from omnivault import Gtk, Window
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
    print("GTK create, generate, save, lock and reopen passed.")
