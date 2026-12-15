---
name: qsp-visuals-and-assets
description: >-
  Use this skill when adding, auditing, or deploying visual assets, images,
  #SceneShowVisual calls, HallMissingGirlShowImage, SandraKitchenShowImage,
  location day/night images, or 32x32 UI action/item icons in the Wild Stallion QSP project.
---

# QSP Visuals, Art Keys & UI Icons Guide

In **«Дикий Жеребец» (Wild Stallion QSP)**, the rule **VISUAL ON EVERY SCREEN (no empty screens)** is strictly enforced across the entire game.

## 1. `#SceneShowVisual` Signature & Usage

Defined in `modules/core/show_image/show_image_helpers.qsps`:
- `ARGS[0]` — future asset path **without extension** (e.g., `'images/events/sandra/kitchen_hook/notice_door_enter'`)
- `ARGS[1]` — mandatory Russian caption describing what is on screen (e.g., `'notice: клиент входит на кухню'`)
- `ARGS[2]` — size: `'small' | 'medium' | 'large' | 'portrait'` (default: `'large'`)
- `ARGS[3]` — preferred real extension: `'webp' | 'png' | 'jpg'` (default: `'webp'`)

Example:
```qsp
gs 'SceneShowVisual', 'images/events/sandra/kitchen_hook/notice_door_enter', 'notice: клиент входит на кухню'
```

### Key Rules:
1. **Place before `*pl` narrative:** Call `SceneShowVisual` in the dispatcher/location logic or at the top of the `PrintText` block before the narrative paragraphs, never scattered inside `USER-OWNED TEXT` prose.
2. **Stub vs Real Art:** By default, `#SceneShowVisual` displays `images/common/hall_scene_stub.png` + `[VIS] caption`. Setting `SceneArtUseReal = 1` before calling `SceneShowVisual` renders the real asset at `ARGS[0]`.
3. **Domain-Specific Wrappers:**
   - Hall missing scenes: `gs 'HallMissingGirlShowImage', ...` (uses `HallMissingArtUseReal`)
   - Sandra kitchen hook: `gs 'SandraKitchenShowImage', ...` (uses `SandraKitchenArtUseReal`)
   - GirlTalk context portraits: `gs 'ShowGirlTalkContextImage', $girl, 'large', $topic`

## 2. UI Action & Item Icons (32×32 px)

- Every `act` must have an icon path as its second argument:
  ```qsp
  gs 'ActUiPrepare', 'Текст действия', 'icon_key'
  act $ActUiLabel, $ActUiIconPath:
      ...
  end
  ```
- Action icons live in `images/common/ui/actions/*.png` (**32×32 px**).
- Item panel buttons (`addobj`) must use `#PanelUiAddGlobalButton` / `#PanelUiIconPath` (group `'item'`, assets in `images/common/ui/*.png`, **32×32 px**).

## 3. Auditing & Deploying Visual Assets

Run these scripts when checking or deploying images:

```powershell
# Game-wide audit of visual calls on every screen
powershell -ExecutionPolicy Bypass -File tools/verify_gamewide_visuals.ps1

# Hall & kitchen visual coverage check
powershell -ExecutionPolicy Bypass -File tools/verify_hall_kitchen_visuals.ps1

# Verify SFW batch art files against key lists
powershell -ExecutionPolicy Bypass -File tools/verify_art_batch_files.ps1

# Verify location day/night and prop assets
python scripts/verify_location_assets.py
python scripts/audit_location_images.py

# Deploy source images from PIc/ into images/
python scripts/deploy_pic_assets.py

# Canonical face fix (InSwapper + Forge CodeFormer)
D:\stable-diffusion-webui-forge\venv\Scripts\python.exe tools/face_swap_canon.py --list-chars
D:\stable-diffusion-webui-forge\venv\Scripts\python.exe tools/face_swap_canon.py --input <src> --output <dst.webp> --char amanda --resize-1280x720
```

## 4. Asset Documentation & Registries

- Hall event visual keys: [ASSET-hall-events-visual.md](../../../docs/ASSET-hall-events-visual.md)
- Location day/night props audit: [AUDIT-location-daynight-props.md](../../../docs/AUDIT-location-daynight-props.md)
- Game-wide visual report: [visual_gamewide_report.txt](../../../tools/visual_gamewide_report.txt)

## 5. AI Art Generation Rules

- **Background crowd limit:** Never generate dense crowds — **maximum 2–3 background people** per scene for clean focus, fewer background artifacts, and lower VRAM pressure.
- **Consolidated folder structure:** Group generated assets into shared folders per story arc/character (e.g., all Amanda + Legare scenes in `images/events/amanda/legare/`), never creating a separate folder per single image.
- **Delete replaced old files:** Whenever deploying newly generated `.webp` assets, always delete old replaced files (`.png`, `.jpg`, obsolete duplicates) in their place.
- **Format & deployment:** `1280×720` `.webp` (`quality=88, method=6`), strictly 1 `.webp` per key under `images/` (no duplicate `.png` copies).
- **Props & fabrics:** Medieval wooden/clay/pewter tableware only (no glass or porcelain); lightweight silhouette-hugging dress fabrics without excess bulk, yet **100% opaque** (zero sheer/transparent skin bleed-through).
- **Ilmater cleanliness canon (body & clothing):** Cult of Ilmater followers (including villagers, apprentices, blacksmiths, neighbor boys, and townsfolk) ALWAYS appear with **clean washed matte skin, clean-shaven male faces, and freshly laundered spotless neat medieval clothing** with zero dirt, grime, soot, stains, or rags (unless a scene explicitly depicts a mud fall or street brawl).
- **Named NPC canon refs & professions:** Create dedicated neutral-background character reference portraits (`D:\ComfyUI_windows_portable\ComfyUI\input\*_canon_ref_768.png`) for recurring named NPCs (e.g. Jens & Bruno, Peter the blacksmith, Otto the tanner's son) reflecting their exact professions so faces and attire remain consistent across scenes.
- **Dual-uniform variants (`_u0` / `_u1`):** For scenes with Amanda or other tavern workers that can occur after switching to the revealing uniform (`GirlUniformLevel[girl] = 1`), generate paired normal (`_u0`) and revealing (`_u1`) frames and dispatch by `GirlUniformLevel`.
- **Authentic medieval cut (Year 1100, zero modern menswear):** Men and artisans must wear period-accurate medieval clothing only (mid-thigh/knee-length loose linen or wool laced tunics/cotes, wide leather belts with pouches, laced medieval jerkins/surcoats, draped chaperon hoods, tailored wool hose, soft leather turnshoes/boots; blacksmith apron secured by plain tied leather straps). **Forbidden:** modern buttoned waistcoats/vests, modern trousers/chinos, derby shoes, or modern aprons with metal clasps/carabiners.
- **Diverse Amanda expressions & angles:** Pull matching emotion/pose references from `D:\PIc\amanda_kohya_v3_pic_quality_dataset` (235 frames, 71 expression/angle variations) tailored to each scene rather than repeating one static frontal reference.
- **Faces, skin & anatomy:** Use each character's canonical face reference directly, matte natural skin (zero oily cheek shine), zero toothy grins (`оскал`), crisp natural eyes without oversized doll styling, and 2 clean anatomically separated hands per character.
- **Canonical face swap + CodeFormer standard:** For character identity consistency after scene generation (`Ideogram 4.6` or raw 1100 AD `SDXL`), run `tools/face_swap_canon.py` (`inswapper_128.onnx` + `Forge CodeFormer` `visibility=0.75, weight=0.65` on a `2.4×` elliptical mask) using `tools/face_canon_refs.json` (single-file or `--batch`). Do **not** run a secondary SDXL `img2img` pass over CodeFormer output (it lowers identity similarity).
