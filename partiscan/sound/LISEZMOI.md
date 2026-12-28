# Banque de sons de la lecture audio

PartiScan lit la partition reconnue avec une banque de sons SoundFont (`.sf2` ou `.sf3`) placée dans
ce dossier, synthétisée par TinySoundFont (`partiscan/native`).

Banque fournie : **MuseScore_General.sf3** (licence MIT, environ 36 Mo), la banque par défaut de
MuseScore 3, conçue pour la musique écrite. Elle n'est pas gardée dans le dépôt Git (taille) :

    python tools/get_soundfont.py

télécharge le fichier et sa licence depuis le miroir officiel de MuseScore
(https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/). Les scripts de fabrication
(MSIX, macOS) l'appellent avant PyInstaller.

Crédits de MuseScore_General (licence MIT) : FluidR3 (Frank Wen), FluidR3Mono (Michael Cowgill),
adaptation pour MuseScore (S. Christian Collins), Temple Blocks (Ethan Winer), Drumline Cymbals
(Michael Schorsch). Les mentions de licence et de crédits doivent accompagner toute redistribution :
le fichier `MuseScore_General_License.md` téléchargé avec la banque est livré avec PartiScan.

Une autre banque peut être choisie dans le mixer (bouton « Banque de sons… »). Sans banque de sons,
PartiScan utilise le synthétiseur MIDI du système (Windows : Microsoft GS Wavetable Synth).
