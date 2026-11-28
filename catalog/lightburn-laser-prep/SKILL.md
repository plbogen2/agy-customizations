---
name: lightburn-laser-prep
description: >-
  Prepare 2D vector designs (SVG, DXF) for LightBurn, Inkscape, and Autodesk
  Fusion "DXF for Laser" workflows. Use when generating or cleaning laser-cut
  or laser-engraved geometry, fixing DPI/unit scaling, compensating for kerf,
  or mapping cut/engrave layers.
---

# LightBurn & Laser-Prep Workflow

Produce clean, dimensionally accurate SVG/DXF files that import cleanly into
**LightBurn** and **Inkscape** from **Autodesk Fusion** (`DXF for Laser`) or
parametric Python scripts.

## Core Checklist

1. **Units & DPI Scaling**
   - Always specify explicit physical units (`mm` or `in`) in SVG `width`,
     `height`, and `viewBox` (avoid unitless `px` exports; Inkscape 1.x uses
     96 DPI, older tools use 72/90 DPI).
   - In DXF, export in `mm` and verify LightBurn's DXF import units match.

2. **Clean Vector Geometry**
   - Convert text/fonts to paths (`Object -> Path` in Inkscape) before saving
     for LightBurn so missing fonts never shift geometry.
   - Join open endpoints into closed loops for **Cut** layers (`0.01 mm`–`0.05 mm`
     tolerance); remove duplicate overlapping lines that cause double-burns.
   - Convert splines/Beziers to polylines only if LightBurn/controller struggles
     with complex curves, keeping chord tolerance `<= 0.05 mm`.

3. **Layer Color Mapping (LightBurn Standard)**
   - Separate operations by distinct stroke colors so LightBurn auto-maps them
     to separate Cut / Line / Fill layers:
     - **Cut (outer/through)**: `#000000` (Black) or `#FF0000` (Red)
     - **Score / Vector Engrave**: `#0000FF` (Blue)
     - **Raster Fill**: `#008000` (Green) or filled closed paths
   - Use hairline stroke (`0.1 mm`) with `fill="none"` for Cut/Score paths.

4. **Kerf & Tab/Slot Joinery**
   - Typical diode/CO2 laser kerf on 3 mm plywood/acrylic is `0.10–0.20 mm`
     total (`0.05–0.10 mm` offset per side).
   - For press-fit tabs/slots (`Box Joint` / `JoinerCAD` / `TimberLine`), apply
     half-kerf outward on tabs and inward on slots—or configure **Kerf Offset**
     per layer in LightBurn rather than baking it into the master CAD sketch.
