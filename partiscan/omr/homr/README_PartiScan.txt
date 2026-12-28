Lecteur de portée de HOMR (https://github.com/liebharc/homr), code sous licence AGPL-3.0 (LICENSE).
Modèles : homr model weights by the homr contributors, https://github.com/liebharc/homr, licensed under
CC BY-SA 4.0 (LICENSE_WEIGHTS.md). L'encodeur *_int8.onnx est leur encodeur converti par tools/quantize_homr.py,
sous la même licence.
Modèles et vocabulaire : version 1.0.0. Générateur MusicXML : version 0.7.1 ; staff2score.for_partiscan lui donne
les symboles de la 1.0.0 sous la forme qu'il connaît.
Seule la partie « transformer » (lecture d'une portée redressée -> suite de symboles) et le
générateur MusicXML sont repris ; les imports « homr. » sont devenus « partiscan.omr.homr. ».
Modèles : transformer/encoder_*.onnx et decoder_*.onnx (publiés par le projet HOMR).
PartiScan l'utilise pour relire les mesures dont le rythme lu est faux (omr/homr_reader.py).
