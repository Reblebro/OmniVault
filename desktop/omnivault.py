"""OmniVault Desktop: a local GTK interface. Run with launch.sh."""
import ctypes
import os
from pathlib import Path
import sys
import time

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gio, GLib, Gdk
from storage import NAME, RECOVERED, Vault, generate
from pykeepass.exceptions import CredentialsError
from nordpass import InvalidImport

IMPORT_SOURCE = "/import/nordpass.csv"


IDLE_LIMIT_NS = 180_000_000_000
SUSPEND_GAP_NS = 2_000_000_000

THEME = b"""
window.vault-window { background: #10121d; color: #f0effa; font-family: Sans; font-size: 14px; }
window.vault-window headerbar { background: #171929; color: #f0effa; }
.brand { font-size: 25px; font-weight: bold; color: #f3f0ff; }
.brand-mark { background: #202741; color: #86e3df; padding: 5px 9px; border-radius: 9px; font-size: 19px; }
.vault-badge { background: #202c3a; color: #9ce9dc; border-radius: 16px; padding: 5px 10px; font-size: 11px; font-weight: bold; }
.vault-subtitle, .vault-empty, .vault-status { color: #bac1d8; }
.panel { background: #191c2d; border: 1px solid #313653; border-radius: 16px; padding: 16px; }
.panel-title { color: #eeeaff; font-size: 17px; font-weight: bold; }
.field-label { color: #cdd1e7; font-size: 12px; font-weight: bold; }
.vault-window button { background: #282d46; color: #f3f0ff; border: 1px solid #3a4261; border-radius: 9px; box-shadow: none; padding: 6px 11px; }
.vault-window button:hover { background: #373953; border-color: #9281c4; }
.vault-window button:disabled { color: #929ab1; background: #1e2336; }
.vault-window button.suggested-action { background: #d3c0ff; color: #1b1430; border-color: #d3c0ff; font-weight: bold; }
.vault-window button.suggested-action:hover { background: #e3d7ff; color: #1b1430; }
.vault-window entry, .vault-window textview text { background: #111522; color: #f3f3fa; border-radius: 8px; caret-color: #ded2ff; }
.vault-window entry { border: 1px solid #434965; padding: 5px 10px; }
.vault-window entry:focus-within { border-color: #d3c0ff; }
.vault-window entry placeholder { color: #a9b2cf; }
.vault-window list { background: transparent; color: #eeeaff; }
.vault-window row { border-radius: 8px; padding: 2px 9px; }
.vault-window row:selected { background: #3c315a; color: #ffffff; }
.vault-window row:hover { background: #323751; }
.vault-status { background: #181b2c; border-radius: 8px; padding: 7px 10px; }
"""

def style_display():
    display = Gdk.Display.get_default()
    if display is not None:
        provider = Gtk.CssProvider()
        provider.load_from_data(THEME)
        Gtk.StyleContext.add_provider_for_display(display, provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)



def boot_clock():
    return time.clock_gettime_ns(time.CLOCK_BOOTTIME)


def sleep_offset():
    return boot_clock() - time.monotonic_ns()


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="OmniVault · Desktop Preview")
        self.add_css_class("vault-window")
        self.set_default_size(900, 660)
        self.vault = None
        self.selection = None
        self.reveal_timer = None
        self.rekey_dialog = None
        self.import_preview = None
        self.last_input = boot_clock()
        self.sleep_mark = sleep_offset()
        self.connect("notify::is-active", self.focus_changed)
        self.connect("close-request", self.close_vault)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.touch)
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.add_controller(keys)
        clicks = Gtk.GestureClick()
        clicks.connect("pressed", self.touch)
        clicks.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.add_controller(clicks)
        GLib.timeout_add_seconds(1, self.check_idle)
        self.show_locked()

    def touch(self, *_):
        # Check before refreshing the timer, including the first click after sleep.
        self.check_idle()
        self.last_input = boot_clock()
        return False

    def check_idle(self):
        if self.vault and self.vault.db is not None:
            idle = boot_clock() - self.last_input >= IDLE_LIMIT_NS
            suspended = sleep_offset() - self.sleep_mark >= SUSPEND_GAP_NS
            if idle or suspended:
                self.lock()
        return True

    @staticmethod
    def button(text, action):
        b = Gtk.Button(label=text)
        b.connect("clicked", lambda *_: action())
        return b

    def page(self, summary):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for m in ("top", "bottom", "start", "end"):
            getattr(outer, f"set_margin_{m}")(20)
        header = Gtk.Box(spacing=10)
        mark = Gtk.Label(label="⊡")
        mark.add_css_class("brand-mark")
        header.append(mark)
        heading = Gtk.Label(label="OmniVault", xalign=0, hexpand=True)
        heading.add_css_class("brand")
        header.append(heading)
        badge = Gtk.Label(label="OFFLINE  ·  PREVIEW")
        badge.add_css_class("vault-badge")
        header.append(badge)
        outer.append(header)
        subtitle = Gtk.Label(label=summary, xalign=0, wrap=True)
        subtitle.add_css_class("vault-subtitle")
        outer.append(subtitle)
        self.banner = Gtk.Label(xalign=0, wrap=True)
        self.banner.add_css_class("vault-status")
        self.set_child(outer)
        return outer

    def show_locked(self):
        root = self.page("Local password vault. Use disposable entries in this preview.")
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        main.add_css_class("panel")
        root.append(main)
        root = main
        self.backup_names = []
        self.creating = False
        self.has_recovered = False
        status = ""
        try:
            probe = Vault(os.environ["OMNIVAULT_DATA"])
            try:
                self.creating = not probe.exists()
                self.backup_names = probe.backups()
                try:
                    self.has_recovered = (probe.path / RECOVERED).is_file()
                except OSError:
                    self.has_recovered = False
            finally:
                probe.close()
        except BlockingIOError:
            status = "Another OmniVault window has the vault open. Close it before continuing."
        except (OSError, ValueError):
            status = "OmniVault can’t read its private folder. Nothing was changed."
        prompt = Gtk.Label(label="Create your first vault" if self.creating else "Unlock your vault", xalign=0)
        prompt.add_css_class("panel-title")
        root.append(prompt)
        self.master = Gtk.PasswordEntry(placeholder_text="Master passphrase")
        self.confirm = Gtk.PasswordEntry(placeholder_text="Repeat master passphrase")
        root.append(self.master)
        if self.creating:
            root.append(self.confirm)
            root.append(Gtk.Label(label="Use the same new passphrase twice. Words and spaces count (20–512 characters).",
                                  xalign=0, wrap=True))
        action = self.button("Create vault" if self.creating else "Unlock",
                             lambda: self.start(self.creating))
        action.add_css_class("suggested-action")
        controls = Gtk.Box(spacing=8)
        controls.append(action)
        if self.has_recovered:
            controls.append(self.button("Open recovered copy", lambda: self.start(False, True)))
        root.append(controls)
        if self.backup_names:
            recovery = Gtk.Box(spacing=8)
            self.backup_choice = Gtk.DropDown.new_from_strings(self.backup_names)
            recovery.append(self.backup_choice)
            recovery.append(self.button("Restore to a separate copy", self.restore))
            root.append(Gtk.Label(label="Use the backup’s passphrase. Restore never replaces the primary.",
                                  xalign=0, wrap=True))
            root.append(recovery)
        self.banner.set_text(status)
        root.append(self.banner)
        self.master.connect("activate", self.submit_master)
        self.confirm.connect("activate", lambda *_: self.start(True))
        self.master.grab_focus()

    def submit_master(self, *_):
        if self.creating:
            self.confirm.grab_focus()
        else:
            self.start(False)

    def restore(self):
        phrase = self.master.get_text()
        self.master.set_text("")
        self.confirm.set_text("")
        index = self.backup_choice.get_selected()
        if not phrase or index >= len(self.backup_names):
            self.banner.set_text("Select a backup and enter its master passphrase.")
            return
        try:
            vault = Vault(os.environ["OMNIVAULT_DATA"])
            try:
                vault.restore(self.backup_names[index], phrase)
            finally:
                vault.close()
        except FileExistsError:
            self.banner.set_text("A recovered copy already exists. No vault was overwritten.")
            return
        except Exception:
            self.banner.set_text("Restore could not be confirmed. Check the passphrase or existing recovered copy.")
            return
        self.show_locked()
        self.banner.set_text("Restored separately. Re-enter its passphrase and choose Open recovered copy.")

    def start(self, create, recovered=False):
        secret, repeat = self.master.get_text(), self.confirm.get_text()
        if not secret:
            self.banner.set_text("Enter the master passphrase first.")
            self.master.grab_focus()
            return
        if create and not 20 <= len(secret) <= 512:
            self.banner.set_text("Use a new master passphrase of 20–512 characters.")
            self.master.grab_focus()
            return
        if create and secret != repeat:
            self.banner.set_text("The two passphrases don’t match. Re-enter the second one.")
            self.confirm.set_text("")
            self.confirm.grab_focus()
            return
        self.master.set_text("")
        self.confirm.set_text("")
        try:
            self.vault = Vault(os.environ["OMNIVAULT_DATA"], recovered=recovered)
            if create:
                self.vault.create(secret)
            else:
                self.vault.unlock(secret)
        except Exception as error:
            self.close_vault()
            if isinstance(error, CredentialsError):
                message = "That passphrase didn’t unlock this vault. Check Caps Lock and try again."
            elif isinstance(error, BlockingIOError):
                message = "Another OmniVault window has the vault open. Close it and retry."
            elif isinstance(error, FileNotFoundError):
                message = "No recovered copy exists yet." if recovered else "No vault exists yet. Use Create vault."
            elif isinstance(error, FileExistsError):
                message = "A vault already exists. Use Unlock; it was not overwritten."
            elif isinstance(error, PermissionError):
                message = "The vault folder or file isn’t accessible. Nothing was opened."
            else:
                message = "The vault operation could not be confirmed. No data was shown."
            if isinstance(error, (FileNotFoundError, FileExistsError)):
                self.show_locked()
            self.banner.set_text(message)
            self.master.grab_focus()
            return
        self.last_input = boot_clock()
        self.sleep_mark = sleep_offset()
        self.show_open()

    def show_open(self):
        recovered = self.vault.name != NAME
        root = self.page("Recovered copy · Read-only · Locks after 3 minutes idle" if recovered else
                         "Unlocked · Locks after 3 minutes idle · No sync or updater")
        top = Gtk.Box(spacing=8)
        self.search = Gtk.SearchEntry(hexpand=True, placeholder_text="Find a title, username or site")
        self.search.connect("search-changed", lambda *_: self.refresh())
        actions_info = Gtk.Label(label="Vault is local and never syncs.", xalign=0, hexpand=True)
        actions_info.add_css_class("vault-subtitle")
        top.append(actions_info)
        if not recovered:
            top.append(self.button("Make encrypted backup", self.make_backup))
            top.append(self.button("Change master passphrase", self.show_rekey))
        top.append(self.button("Lock", self.lock))
        root.append(top)
        if not recovered and Path(IMPORT_SOURCE).is_file():
            bar = Gtk.Box(spacing=8)
            bar.append(self.button("Preview NordPass import", self.preview_nordpass))
            self.import_button = self.button("Import listed passwords", self.import_nordpass)
            self.import_button.set_sensitive(False)
            bar.append(self.import_button)
            root.append(bar)
        columns = Gtk.Box(spacing=12, vexpand=True)
        root.append(columns)
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, width_request=218)
        sidebar.add_css_class("panel")
        columns.append(sidebar)
        label = Gtk.Label(label="Entries", xalign=0)
        label.add_css_class("panel-title")
        sidebar.append(label)
        sidebar.append(self.search)
        self.rows = Gtk.ListBox()
        self.rows.connect("row-selected", self.select_entry)
        empty = Gtk.Label(label="No matching entries", wrap=True)
        empty.add_css_class("vault-empty")
        self.rows.set_placeholder(empty)
        scroll = Gtk.ScrolledWindow(vexpand=True, min_content_height=140)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(self.rows)
        sidebar.append(scroll)
        editor = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
        editor.add_css_class("panel")
        columns.append(editor)
        caption = Gtk.Label(label="Entry details", xalign=0)
        caption.add_css_class("panel-title")
        editor.append(caption)
        self.title_field = Gtk.Entry(placeholder_text="Title")
        self.user_field = Gtk.Entry(placeholder_text="Username or email")
        self.url_field = Gtk.Entry(placeholder_text="Website (optional)")
        self.password = Gtk.PasswordEntry(placeholder_text="Password")
        for label, field in (("Title", self.title_field), ("Username or email", self.user_field),
                             ("Website", self.url_field), ("Password", self.password)):
            if recovered:
                field.set_editable(False)
            hint = Gtk.Label(label=label, xalign=0)
            hint.add_css_class("field-label")
            editor.append(hint)
            editor.append(field)
        controls = Gtk.Box(spacing=8)
        if not recovered:
            controls.append(self.button("New", self.reset_form))
            controls.append(self.button("Generate", self.generate_password))
            self.symbols = Gtk.CheckButton(label="Symbols", active=True)
            controls.append(self.symbols)
        controls.append(self.button("Show for 12s", self.show_secret))
        controls.append(self.button("Recovery note", self.toggle_notes))
        editor.append(controls)
        if not recovered:
            save = self.button("Save entry", self.save)
            save.add_css_class("suggested-action")
            save.set_halign(Gtk.Align.END)
            editor.append(save)
        self.notes_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
        self.notes_panel.append(Gtk.Label(label="Private note / recovery codes. Save before switching windows.", xalign=0, wrap=True))
        self.notes_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, editable=not recovered)
        self.notes_buffer = self.notes_view.get_buffer()
        notes_scroll = Gtk.ScrolledWindow(min_content_height=95)
        notes_scroll.set_child(self.notes_view)
        self.notes_panel.append(notes_scroll)
        editor.append(self.notes_panel)
        self.revealed = Gtk.Label(xalign=0, wrap=True, visible=False, selectable=False)
        editor.append(self.revealed)
        root.append(self.banner)
        self.refresh()

    def focus_changed(self, *_):
        self.hide_secret()
        if not self.is_active() and hasattr(self, "notes_panel") and self.notes_panel.get_visible():
            self.hide_notes()
            if self.vault:
                self.banner.set_text("Recovery note hidden. Unsaved changes to the note were cleared.")

    def toggle_notes(self):
        self.hide_secret()
        if self.notes_panel.get_visible():
            self.hide_notes()
            self.banner.set_text("Recovery note hidden. Unsaved changes to the note were cleared.")
            return
        saved = (self.selection.notes or "") if self.selection is not None else ""
        self.notes_buffer.set_text(saved)
        self.notes_panel.set_visible(True)
        self.notes_view.grab_focus()

    def hide_notes(self):
        if hasattr(self, "notes_panel"):
            self.notes_buffer.set_text("")
            self.notes_panel.set_visible(False)

    def show_secret(self):
        self.hide_secret()
        value = self.password.get_text()
        if value and self.is_active():
            self.revealed.set_text(value)
            self.revealed.set_visible(True)
            self.reveal_timer = GLib.timeout_add_seconds(12, self.expire_reveal)

    def expire_reveal(self):
        self.reveal_timer = None
        self.hide_secret()
        return False

    def hide_secret(self):
        if self.reveal_timer is not None:
            GLib.source_remove(self.reveal_timer)
            self.reveal_timer = None
        if hasattr(self, "revealed"):
            self.revealed.set_text("")
            self.revealed.set_visible(False)

    def generate_password(self):
        self.hide_secret()
        self.password.set_text(generate(symbols=self.symbols.get_active()))
        self.banner.set_text("Generated 32 characters. Save to keep it.")

    def reset_form(self):
        self.hide_secret()
        self.hide_notes()
        self.rows.unselect_all()
        self.selection = None
        for field in (self.title_field, self.user_field, self.url_field, self.password):
            field.set_text("")

    def refresh(self):
        if self.vault is None:
            return
        while self.rows.get_first_child():
            self.rows.remove(self.rows.get_first_child())
        query = self.search.get_text().casefold()
        for entry in sorted(self.vault.entries(), key=lambda e: (e.title or "").casefold()):
            values = [entry.title or "", entry.username or "", entry.url or ""]
            if query and not any(query in value.casefold() for value in values):
                continue
            row = Gtk.ListBoxRow()
            row.entry = entry
            row.set_child(Gtk.Label(label=values[0], xalign=0, margin_top=7, margin_bottom=7))
            self.rows.append(row)
        self.banner.set_text("Choose a login or add a new one.")

    def select_entry(self, _, row):
        self.hide_secret()
        self.hide_notes()
        if row is not None:
            e = row.entry
            self.selection = e
            for field, value in ((self.title_field, e.title), (self.user_field, e.username),
                                 (self.url_field, e.url), (self.password, e.password)):
                field.set_text(value or "")

    def preview_nordpass(self):
        self.hide_secret()
        self.import_preview = None
        self.import_button.set_sensitive(False)
        try:
            report = self.vault.preview_import(IMPORT_SOURCE)
        except InvalidImport as error:
            self.banner.set_text(str(error))
            return
        self.import_preview = report
        _, added, duplicates, conflicts, unsupported = report
        self.banner.set_text(f"New: {added} · Already saved: {duplicates} · Conflicts left alone: "
                             f"{conflicts} · Unsupported CSV rows: {unsupported}. "
                             "Passkeys do not transfer via CSV.")
        self.import_button.set_sensitive(bool(added))

    def import_nordpass(self):
        if self.import_preview is None:
            return
        previous, self.import_preview = self.import_preview, None
        self.import_button.set_sensitive(False)
        try:
            count = self.vault.apply_import(IMPORT_SOURCE, previous)
        except InvalidImport as error:
            self.banner.set_text(str(error))
            return
        except Exception:
            if self.vault.db is None:
                self.lock()
            self.banner.set_text("Couldn’t confirm the import. Reopen the vault and verify before retrying.")
            return
        self.reset_form()
        self.refresh()
        self.banner.set_text(f"Added {count} passwords. The CSV remains on disk; keep it private.")

    def show_rekey(self):
        if self.vault is None or self.vault.db is None or self.vault.name != NAME:
            return
        if self.rekey_dialog is not None:
            self.rekey_dialog.present()
            return
        self.hide_secret()
        dialog = Gtk.Window(title="Change master passphrase", transient_for=self, modal=True,
                            destroy_with_parent=True, default_width=480)
        dialog.add_css_class("vault-window")
        self.rekey_dialog = dialog
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        panel.add_css_class("panel")
        dialog.set_child(panel)
        panel.append(Gtk.Label(label="Old backups keep their old phrase. Make a fresh backup after changing it.",
                               xalign=0, wrap=True))
        fields = tuple(Gtk.PasswordEntry(placeholder_text=hint) for hint in
                       ("Current master passphrase", "New master passphrase", "Repeat new passphrase"))
        for field in fields:
            panel.append(field)
        status = Gtk.Label(xalign=0, wrap=True)
        panel.append(status)

        def clean(*_):
            for field in fields:
                field.set_text("")
            if self.rekey_dialog is dialog:
                self.rekey_dialog = None
            self.rekey_fields = None
            self.rekey_apply = None
            return False

        def change():
            if self.vault is None or self.vault.db is None:
                dialog.close()
                return
            current, new, repeat = (field.get_text() for field in fields)
            if not current:
                status.set_text("Enter your current master passphrase.")
                return
            try:
                self.vault.change_passphrase(current, new, repeat)
            except CredentialsError:
                fields[0].set_text("")
                status.set_text("The current passphrase didn’t unlock this vault.")
                return
            except ValueError as error:
                if self.vault.db is not None:
                    status.set_text(str(error))
                    return
                dialog.close()
                self.lock()
                self.banner.set_text("Change not confirmed. Try unlocking before trying again.")
                return
            except Exception:
                dialog.close()
                self.lock()
                self.banner.set_text("Change not confirmed. Try unlocking before trying again.")
                return
            dialog.close()
            self.lock()
            self.banner.set_text("Passphrase changed. Unlock with the new phrase and make a fresh backup.")

        actions = Gtk.Box(spacing=8)
        button = self.button("Change and lock", change)
        button.add_css_class("suggested-action")
        actions.append(self.button("Cancel", dialog.close))
        actions.append(button)
        panel.append(actions)
        dialog.connect("close-request", clean)
        self.rekey_fields = fields
        self.rekey_apply = button
        dialog.present()
        fields[0].grab_focus()

    def make_backup(self):
        self.hide_secret()
        try:
            name = self.vault.backup()
        except Exception:
            self.banner.set_text("Couldn’t verify the backup. The primary vault was not changed.")
            return
        self.banner.set_text(f"Verified encrypted backup: {name}. Copy it to a separate drive.")

    def save(self):
        self.hide_secret()
        note = None
        if self.notes_panel.get_visible():
            note = self.notes_buffer.get_text(*self.notes_buffer.get_bounds(), False)
        try:
            self.vault.put(self.title_field.get_text(), self.user_field.get_text(),
                           self.password.get_text(), self.url_field.get_text(), self.selection, notes=note)
        except Exception:
            if self.vault.db is None:
                self.lock()
                self.banner.set_text("Save could not be confirmed. Unlock and verify before retrying.")
            else:
                self.banner.set_text("Couldn’t save. Check the fields.")
            return
        self.reset_form()
        self.refresh()
        self.banner.set_text("Saved to the encrypted local vault.")

    def close_vault(self, *_):
        if self.rekey_dialog is not None:
            self.rekey_dialog.close()
        self.import_preview = None
        self.hide_secret()
        self.hide_notes()
        if hasattr(self, "password"):
            self.password.set_text("")
        if hasattr(self, "rows"):
            while self.rows.get_first_child():
                self.rows.remove(self.rows.get_first_child())
        self.selection = None
        if self.vault:
            self.vault.close()
            self.vault = None
        return False

    def lock(self):
        self.close_vault()
        self.show_locked()


def main():
    if os.environ.get("OMNIVAULT_DATA") != "/vault":
        raise SystemExit("Run OmniVault with the included offline launcher.")
    interfaces = [line.split(":")[0].strip()
                  for line in Path("/proc/net/dev").read_text().splitlines()[2:]]
    if any(interface != "lo" for interface in interfaces):
        raise SystemExit("Off-device network interface detected. Vault not opened.")
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(4, 0, 0, 0, 0) != 0 or libc.prctl(3, 0, 0, 0, 0) != 0:
        raise SystemExit("Cannot disable process dumps. Vault not opened.")
    GLib.set_prgname("org.omnivareth.OmniVault")
    GLib.set_application_name("OmniVault")
    app = Gtk.Application(application_id="org.omnivareth.OmniVault",
                          flags=Gio.ApplicationFlags.NON_UNIQUE)
    def activate(*_):
        style_display()
        Window(app).present()
    app.connect("activate", activate)
    return app.run([])


if __name__ == "__main__":
    sys.exit(main())
