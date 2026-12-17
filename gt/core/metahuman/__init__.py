"""
MetaHuman - Helpers for using MetaHuman characters (face and body) with gt-tools.

Epic's "MetaHuman for Maya" package (downloaded from Fab) does the heavy lifting: it reads DNA files, assembles
the rig and evaluates it with the RigLogic plugin (embeddedRL4). These modules find that package, load it into
Maya, turn a MetaHuman Creator "DCC Export" folder into a reusable character package (face and body), fit the face
to custom meshes and map the body skeleton to the auto rigger biped.

Where things live:
    metahuman_constants.py   Names, file names, versions and links shared by every module.
    package_env.py           Finds and validates the MetaHuman for Maya package (pure Python).
    session_env.py           Loads the package into the running Maya session and checks plugins.
    export_folder.py         Reads a MetaHuman Creator DCC Export folder (pure Python).
    dna_info.py              Reads DNA summaries with Epic's DNA bindings (lazy imports).
    package_install.py       Copies or extracts the package into "<gt-tools>/external" and trusts that folder.
    character_package.py     Character package manifest: parts, files, fit and report (pure Python).
    capability_report.py     Builds the "what is kept / changed / lost" rows (pure Python).
    landmarks.py             Facial landmark definitions used for fitting (pure Python).
    fit_math.py              Similarity and RBF fitting math (numpy only).
    assembly.py              Runs the assembly worker in a separate mayapy process.
    assembly_worker.py       Script executed by mayapy: assembles the face and body rigs and saves them.
    package_builder.py       Prepares and finalizes package builds (pure Python).
    dna_calibration.py       Writes fitted joint and vertex positions into a new DNA file.
    fit_runtime.py           Maya scene side of fitting (landmarks, preview, heatmap, calibration data).
    face_rig_runtime.py      Imports a face package into a rig and connects it.
    body_rig_runtime.py      Imports the body rig and constrains it to rig joints.
    biped_mapping.py         Maps MetaHuman body joints to auto rigger biped guides (pure Python).
    landmark_guides.py       Renders the landmark guide pictures shown in tooltips (numpy + Qt).
"""
