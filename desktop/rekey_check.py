import tempfile, os
from pathlib import Path
from unittest.mock import patch
from omnivault import Gtk, Gio, Window
from storage import NAME, Vault
old="fictitious old cedar tide lantern"
new="fictitious new river purple quartz"

with tempfile.TemporaryDirectory() as t:
 root=Path(t)/"vault"
 os.environ["OMNIVAULT_DATA"]=str(root)
 app=Gtk.Application(application_id="org.omnivareth.ChangeTest",flags=Gio.ApplicationFlags.NON_UNIQUE)
 assert app.register()
 w=Window(app)
 w.show_rekey()
 assert w.rekey_dialog is None
 w.master.set_text(old); w.confirm.set_text(old); w.start(True)
 w.vault.put("Test account","sample","fake-value",notes="recovery line")
 name=w.vault.backup()
 before=(root/NAME).read_bytes()
 original_backup=(root/name).read_bytes()
 w.show_rekey()
 w.rekey_dialog.close()
 assert w.rekey_dialog is None and before==(root/NAME).read_bytes()
 w.show_rekey()
 for field,value in zip(w.rekey_fields,("wrong current phrase",new,new)):
  field.set_text(value)
 w.rekey_apply.emit("clicked")
 assert w.rekey_dialog is not None and before==(root/NAME).read_bytes()
 for field,value in zip(w.rekey_fields,(old,new,new)):
  field.set_text(value)
 w.rekey_apply.emit("clicked")
 assert w.vault is None and w.rekey_dialog is None
 assert "Passphrase changed" in w.banner.get_text(), w.banner.get_text()
 w.master.set_text(old); w.start(False)
 assert w.vault is None
 w.master.set_text(new); w.start(False)
 assert w.vault and w.vault.entries()[0].notes=="recovery line"
 w.lock()
 assert (root/name).read_bytes()==original_backup
 v=Vault(root)
 try:
  v.restore(name,old)
  v.unlock(new)
  baseline=(root/NAME).read_bytes()
  with patch("storage.os.replace",side_effect=OSError("test failure")):
   try: v.change_passphrase(new,old,old)
   except OSError: pass
   else: raise AssertionError("didn't stop on a failed save")
  assert baseline==(root/NAME).read_bytes() and v.db is None
 finally: v.close()
 copy=Vault(root,recovered=True)
 try:
  copy.unlock(old); assert copy.entries()[0].password=="fake-value"
 finally: copy.close()
 print("GTK rekey: locked access blocked, cancel safe, wrong current rejected, new passphrase works, old backup intact, interrupted save preserved.")
