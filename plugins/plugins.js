// ---------- NUKE PLUGINS LIST ----------
// Managed by admin.html. Each entry becomes a card in the "Nuke Plugins"
// section of index.html. If you edit by hand, keep it valid JSON
// (double quotes around every key and string), newest first.

window.TRELIAZORI_PLUGINS = [
  {
    "name": "Treliazori CyclesAOVRebuild",
    "version": "1.0",
    "date": "2026-11-27",
    "file": "plugins/Treliazori_CyclesAOVRebuild_v1.0.zip",
    "description": "Rebuild a Blender Cycles beauty from its light passes in one node, with per-pass grading, masking and a built-in difference check.",
    "features": [
      "(Direct + Indirect) × Color for Diffuse, Glossy, Transmission",
      "Volume, Emission and Environment",
      "Light, gain, saturation and mute per pass",
      "Auto-detects view layers and Blender pass names",
      "Remainder safety net and difference check",
      "Mask input for Cryptomatte grading"
    ],
    "compatibility": "Nuke 13+ · Blender Cycles multilayer EXR",
    "install": "import TreliazoriCyclesAOVRebuild\nnuke.menu('Nodes').addCommand('TRELIAZORI/Cycles AOV Rebuild', 'TreliazoriCyclesAOVRebuild.create()')"
  }
];
