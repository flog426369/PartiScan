Lecteur de portée de HOMR (https://github.com/liebharc/homr), version 0.7.1, licence AGPL-3.0 (LICENSE).
Seule la partie « transformer » (lecture d'une portée redressée -> suite de symboles) et le
générateur MusicXML sont repris ; les imports « homr. » sont devenus « partiscan.omr.homr. ».
Modèles : transformer/encoder_*.onnx et decoder_*.onnx (publiés par le projet HOMR).
PartiScan l'utilise pour relire les mesures dont le rythme lu est faux (omr/homr_reader.py).
