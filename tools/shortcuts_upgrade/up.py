import sys,os,json
repo,step=sys.argv[1:3]; sys.path.insert(0,repo); os.chdir(repo)
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings,Qt
QApplication.setAttribute(Qt.AA_ShareOpenGLContexts); app=QApplication([])
st=QSettings("PartiScan","PartiScan")
from partiscan.gui.main_window import MainWindow
from partiscan.gui.preferences import PreferencesDialog
def E(d):
    if step=='save':
        from PySide6.QtGui import QKeySequence
        for i,(a,ed) in enumerate(d.edits.items()): ed.setKeySequence(QKeySequence(f"Ctrl+Alt+Shift+F{i%24+1}, F{i//24+1}"))
PreferencesDialog.exec=lambda d:(E(d),1)[1]
w=MainWindow()
exp=json.load(open('/tmp/up.json')) if step!='save' else None
def cmp(t,m): print(t,'identiques',sum(m.get(a)==v for a,v in exp.items()),'/',len(exp))
if step=='save':
    pass
    w.edit_preferences(); json.dump(w.keymap.mapping,open('/tmp/up.json','w')); w.settings.sync(); print('saved',len(w.keymap.mapping))
else:
    cmp('au démarrage',w.keymap.mapping); w.edit_preferences(); cmp('après Préférences OK',w.keymap.mapping)
    st.sync(); cmp('relu',json.loads(st.value('keymap'))['mapping'])
sys.stdout.flush(); os._exit(0)
