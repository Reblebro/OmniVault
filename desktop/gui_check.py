import os, tempfile
from pathlib import Path
from gi.repository import Gio
import omnivault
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
    w.sleep_mark -= 2 * SUSPEND_GAP_NS
    w.check_idle()
    assert w.vault is None
    source = Path(t) / "nordpass-test.csv"
    source.write_text("name,username,password,type\nLantern,sailor,fake-sample,password\n")
    source.chmod(0o600)
    omnivault.IMPORT_SOURCE = str(source)
    w.master.set_text(text)
    w.start(False)
    w.preview_nordpass()
    assert "New: 1" in w.banner.get_text()
    w.import_nordpass()
    assert "Added 1" in w.banner.get_text()
    w.lock()
    w.master.set_text(text)
    w.start(False)
    assert sorted(e.title for e in w.vault.entries()) == ["Lantern", "Workshop test"]
    w.lock()
    w.master.set_text(text)
    w.start(False)
    w.title_field.set_text("Two backup codes")
    w.toggle_notes()
    codes = "fictitious-case-a\nfictitious-case-b"
    w.notes_buffer.set_text(codes)
    w.save()
    assert not w.notes_panel.get_visible()
    w.lock()
    w.master.set_text(text)
    w.start(False)
    row = w.rows.get_first_child()
    while row.entry.title != "Two backup codes":
        row = row.get_next_sibling()
    w.select_entry(None, row)
    assert not w.notes_panel.get_visible()
    w.toggle_notes()
    assert w.notes_buffer.get_text(*w.notes_buffer.get_bounds(), False) == codes
    w.focus_changed()
    assert not w.notes_panel.get_visible()
    assert w.notes_buffer.get_char_count() == 0
    w.lock()
    print("GTK recovery-note entry, persistence, masking, import and backup passed.")
