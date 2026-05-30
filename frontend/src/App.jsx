import React, { useState, useCallback, useEffect, useRef } from 'react'
import { getServerUrl, setServerUrl } from './serverConfig.js'
import useComfyWS from './hooks/useComfyWS.js'
import useComfyModels from './hooks/useComfyModels.js'

// ── Pipeline stage definitions ────────────────────────────────────────────────

const ALL_STAGES = [
  {
    id: 'storyboard',
    label: 'Story Brief',
    subtitle: 'Your vision drives every stage — character, scene, mood, and narrative propagate downstream automatically',
    color: '#a78bfa',
    dataOut: 'SCRIPT',
    always: false,
    defaultOn: false,
    fields: [
      { id: 'sb_character', label: 'Character / Subject',   type: 'textarea', configKey: 'character', rows: 2, placeholder: 'A battle-worn female knight in her 30s, dark iron armor with glowing runes, determined expression...' },
      { id: 'sb_scene',     label: 'Scene & Setting',       type: 'textarea', configKey: 'scene',     rows: 2, placeholder: 'Standing at the edge of a burning fortress at dusk, ash falling like snow, smoldering ruins behind her...' },
      { id: 'sb_script',    label: 'Script / Play-by-Play', type: 'textarea', configKey: 'script',    rows: 5, placeholder: 'INT. RUINED FORTRESS — DUSK\n\nShe pauses at the threshold, sword raised. Behind her, the city burns.\n\nSHOT: Wide — her silhouette against the fire. Pull back slowly.\nSHOT: Close on her face. Resolve, not fear.\n...' },
      { id: 'sb_mood',      label: 'Mood & Tone',           type: 'select',   configKey: 'mood',      default: 'cinematic', options: [
        { value: 'cinematic',  label: 'Cinematic — epic, wide frame, composed' },
        { value: 'dramatic',   label: 'Dramatic — tense, emotional, high contrast' },
        { value: 'dreamlike',  label: 'Dreamlike — surreal, soft, slow' },
        { value: 'gritty',     label: 'Gritty — raw, handheld, desaturated' },
        { value: 'euphoric',   label: 'Euphoric — bright, energetic, saturated' },
        { value: 'horror',     label: 'Horror — dark, unsettling, deep shadows' },
        { value: 'whimsical',  label: 'Whimsical — playful, warm, illustrative' },
      ]},
      { id: 'sb_camera',    label: 'Camera Style',          type: 'select',   configKey: 'camera_style', default: 'smooth', options: [
        { value: 'smooth',   label: 'Smooth — stabilized, composed' },
        { value: 'handheld', label: 'Handheld — natural, documentary feel' },
        { value: 'dolly',    label: 'Dolly — slow push-in toward subject' },
        { value: 'orbital',  label: 'Orbital — circles the subject' },
        { value: 'static',   label: 'Static — locked off, no movement' },
      ]},
      { id: 'sb_sketches',  label: 'Storyboard / References', type: 'multi-image', slot: 'import', optional: true, hint: 'Your rough sketches, reference images, mood board — these anchor the concept stage to your exact vision' },
    ],
  },
  {
    id: 'layout',
    label: 'Scene Layout',
    subtitle: 'Lock pose, depth, and composition before generation — your structure, AI fills the detail',
    color: '#c084fc',
    dataOut: 'LAYOUT',
    always: false,
    fields: [
      { id: 'lay_desc',   label: 'Scene Description',     type: 'textarea', configKey: 'description', rows: 3, optional: true, placeholder: 'Describe the spatial layout — e.g. "circular room, 8 people standing in a ring, one figure at the edge looking in". If no sketch is uploaded below, this generates a composition sketch automatically when the pipeline runs.' },
      { id: 'lay_count',  label: 'Number of People / Figures', type: 'slider', configKey: 'num_figures', min: 0, max: 20, default: 0, step: 1, zeroLabel: 'auto', hint: 'Enforce an exact figure count — overrides any number in the description. Generates a silhouette reference and forces the count in the prompt. "auto" detects from description.' },
      { id: 'lay_pose',   label: 'Pose Reference',        type: 'image',  slot: 'import',    optional: true, hint: 'Your photo, sketch, or 3D render — DWPose reads the skeleton and the AI matches it exactly' },
      { id: 'lay_depth',  label: 'Depth / Structure',     type: 'image',  slot: 'direction', optional: true, hint: 'Your depth map or reference scene — controls spatial layout and foreground/background separation' },
      { id: 'lay_sketch', label: 'Sketch / Lines',        type: 'image',  slot: 'zone1',     optional: true, hint: 'Upload your own sketch, or leave empty and fill the description above — the AI will generate one' },
      { id: 'lay_shot',   label: 'Shot Type',             type: 'select', configKey: 'shot_type', default: 'medium', options: [
        { value: 'wide',          label: 'Wide — full environment, establishing' },
        { value: 'medium',        label: 'Medium — torso up, standard' },
        { value: 'close',         label: 'Close-up — face or detail focus' },
        { value: 'over_shoulder', label: 'Over Shoulder — conversation depth' },
        { value: 'aerial',        label: 'Aerial — top-down, bird\'s eye' },
        { value: 'dutch',         label: 'Dutch Angle — tilted, tension' },
      ]},
      { id: 'lay_cn', label: 'ControlNet Strength', type: 'slider', configKey: 'cn_strength', min: 0.3, max: 1.0, default: 0.85, step: 0.05, hint: 'How closely to follow the reference structure' },
    ],
  },
  {
    id: 'concept',
    label: 'Character & Scene Design',
    subtitle: 'The heart of your vision — generate or bring in your own artwork to establish the look',
    color: '#60a5fa',
    dataOut: 'IMAGE',
    always: false,
    defaultOn: true,
    fields: [
      { id: 'style_preset', label: 'Film / Art Style', type: 'select', configKey: 'style_preset', default: '', options: [
        { value: '',          label: 'Open — your prompt drives everything' },
        { value: '3d_render', label: '3D Cinematic — Octane/Cinema4D, PBR materials, ZBrush quality' },
        { value: 'realistic', label: 'Live Action Film — cinematic photo, shallow DOF, skin detail' },
        { value: 'painterly', label: 'Film Concept Art — matte painting, VFX studio quality' },
        { value: 'stylized',  label: 'Game Cinematic — bold silhouette, cel-shaded, AAA concept art' },
        { value: 'anime',     label: 'Animated Feature — production key visual, clean line art' },
        { value: 'sketch',    label: 'Concept Sketch — professional pencil, line weight variation' },
        { value: '2d_flat',   label: 'Graphic Novel — bold ink outlines, vector, editorial style' },
        { value: 'pixel_art',   label: 'Pixel Art — retro sprite, crisp pixels, limited palette' },
        { value: 'stop_motion', label: 'Stop Motion — claymation, Laika/Aardman, handcrafted puppet aesthetic' },
      ]},
      { id: 'concept_subject', label: 'Subject / Character', type: 'textarea', configKey: 'subject', rows: 2, optional: true, placeholder: 'Who or what is the focus — e.g. "a weathered astronaut in a cracked helmet, mid-40s, determined"' },
      { id: 'concept_scene',   label: 'Scene & Setting',     type: 'textarea', configKey: 'scene',   rows: 2, optional: true, placeholder: 'Where, when, what\'s happening — e.g. "floating debris field at the edge of a dying star, golden hour"' },
      { id: 'prompt',      label: 'Additional Details',   type: 'textarea',      configKey: 'prompt',          rows: 3, placeholder: 'Materials, surface detail, lighting specifics, mood notes — supplements Subject/Scene above', hint: 'Emphasis dial: wrap any phrase as (phrase:1.3) to make the model follow it harder, or (phrase:0.7) to downplay it (1.0 = neutral). Use this when one element keeps getting ignored or overpowering the rest. Full prompts are now encoded — long descriptions no longer get cut off.' },
      { id: 'output_mode',  label: 'Output Type',     type: 'select', configKey: 'output_mode',  default: 'single', options: [
        { value: 'single',     label: 'Single image' },
        { value: 'stylesheet', label: 'Character Stylesheet — multi-view turnaround (wider canvas)' },
      ]},
      { id: 'concept_res', label: 'Output Resolution', type: 'select', configKey: 'aspect_ratio', default: '1344x768', options: [
        { value: '1344x768',  label: '16:9 — 1344×768 (default, cinematic)' },
        { value: '1008x1008', label: '1:1 — 1008×1008 (square)' },
        { value: '1152x896',  label: '4:3 — 1152×896' },
        { value: '1344x576',  label: '2.35:1 — 1344×576 (anamorphic wide)' },
        { value: '768x1344',  label: '9:16 — 768×1344 (portrait)' },
      ], hint: 'All options are SDXL-native resolutions that avoid the MPS attention overflow.' },
      { id: 'concept_imp', label: 'Visual Reference', type: 'multi-image', slot: 'import', optional: true, hint: 'Character designs, environment references, mood images — used as inspiration for the generation, not recreated pixel-by-pixel. Set Reference Freedom below to control how much the AI interprets vs follows.' },
      // ── Advanced (collapsed by default) ─────────────────────────────────
      { id: 'neg',         label: 'Exclude from Output',  type: 'textarea',      configKey: 'negative_prompt', optional: true, rows: 2, placeholder: 'blurry, low quality, watermark...', advanced: true },
      { id: 'concept_neg_embed',    label: 'Negative Embeddings', type: 'text',  configKey: 'neg_embed_tokens', optional: true, placeholder: 'EasyNegative, bad_hands, bad-artist-anime', hint: 'Negative textual inversion tokens — e.g. EasyNegative, bad_hands. Dramatically cleans up anatomy and quality failures.', advanced: true },
      { id: 'concept_ipa_mode',     label: 'Reference Mode',     type: 'select',       configKey: 'ipa_mode',      default: 'style', optional: true, options: [
        { value: 'style',    label: 'Style — aesthetic, look & feel (default)' },
        { value: 'identity', label: 'Identity — face & character match (PLUS FACE model)' },
        { value: 'balanced', label: 'Balanced — style + composition at medium strength' },
        { value: 'color',    label: 'Color — palette and lighting transfer only' },
      ], hint: 'How reference images guide the generation — Style for look, Identity for face consistency (IP-Adapter)', advanced: true },
      { id: 'concept_refs', label: 'Additional References', type: 'multi-image', optional: true, hint: 'Extra reference images blended in — each at its own strength.', advanced: true },
      { id: 'concept_ref_cn_strength', label: 'Reference Composition', type: 'slider', configKey: 'ref_cn_strength', min: 0, max: 1.0, default: 0.35, step: 0.05, optional: true, hint: 'How strongly a reference image’s layout/composition is enforced (depth ControlNet). 0 = ignore composition (style only) · 0.35 = gentle guide · 0.7+ = closely match the reference’s framing. Raise this when "follow my reference more"; lower it when the reference is fighting your prompt.', advanced: true },
      { id: 'concept_lora',          label: 'LoRA',               type: 'lora-select',  configKey: 'lora_name',     optional: true, hint: 'LoRA fine-tune from your ComfyUI loras/ folder — injects learned style, character, or concept into the model.', advanced: true },
      { id: 'concept_lora_trigger', label: 'LoRA Trigger Word',  type: 'text',         configKey: 'lora_trigger',  optional: true, placeholder: 'e.g. "ohwx person", "my_style", "TOK"', advanced: true },
      { id: 'concept_lora_strength',label: 'LoRA Strength',      type: 'slider',       configKey: 'lora_strength', min: 0.1, max: 1.5, default: 0.75, step: 0.05, hint: '0.5–0.8 blends subtly · 1.0 full effect · >1.0 may degrade quality', advanced: true },
      { id: 'concept_embed',         label: 'Embedding Tokens',   type: 'text',   configKey: 'embed_tokens',     optional: true, placeholder: '<my_character>, <my_style>', hint: 'Textual Inversion tokens — prepended to positive prompt to activate learned concepts.', advanced: true },
      { id: 'concept_quality_mode', label: 'Quality Mode',        type: 'select', configKey: 'quality_mode',    default: 'standard', options: [
        { value: 'standard', label: 'Standard — DPM++ 2M Karras, fast and excellent' },
        { value: 'max',      label: 'Max Quality — DPM++ 3M SDE, sharper detail (45 steps, slower)' },
      ], hint: 'Max Quality uses DPM++ 3M SDE Karras which produces noticeably sharper material detail and facial features at the cost of ~30% more generation time.', advanced: true },
      { id: 'ckpt',        label: 'Model',            type: 'model-select',  configKey: 'checkpoint',      modelType: 'checkpoints', advanced: true },
      { id: 'steps',       label: 'Steps',            type: 'slider',        configKey: 'steps',           min: 10, max: 60, default: 35, step: 1,   hint: 'More steps = higher quality, slower generation. 35+ recommended for complex scenes.', advanced: true },
      { id: 'guidance',    label: 'Prompt Strength',  type: 'slider',        configKey: 'cfg',             min: 1,  max: 20, default: 6.0, step: 0.5, hint: '5–7 is ideal for Juggernaut XL — higher values follow the prompt more strictly but can over-saturate', advanced: true },
      { id: 'concept_seed', label: 'Seed', type: 'text', configKey: 'seed', optional: true, advanced: true, placeholder: 'blank = random each run', hint: 'Lock a seed for reproducible iteration: same seed + same inputs = the same image, so changing ONE input shows its exact effect instead of being lost in random noise. Each result shows the seed it used — click "Lock this seed" to pin a look you like, then refine. Blank = fresh random image every run.' },
      { id: 'use_refiner', label: 'SDXL Refiner Pass',type: 'select',        configKey: 'use_refiner',     default: 'no', optional: true, options: [
        { value: 'no',  label: 'Off' },
        { value: 'yes', label: 'On — sharper details (requires sd_xl_refiner_1.0.safetensors)' },
      ], hint: 'Adds a second refinement pass with the SDXL refiner model. Significantly improves detail clarity.', advanced: true },
      { id: 'ref_denoise', label: 'Reference Freedom', type: 'slider',      configKey: 'ref_denoise',     min: 0.1, max: 0.9, default: 0.75, step: 0.05, optional: true, hint: '0.3–0.5 = stays very close to the reference image · 0.6–0.75 = generates freely but inspired by it · 0.8–0.9 = reference is a loose mood/style hint only', advanced: true },
    ],
  },
  {
    id: 'refine',
    label: 'Detail Pass',
    subtitle: 'Fix faces and hands — preserves your character\'s features exactly as designed',
    color: '#38bdf8',
    dataOut: 'IMAGE',
    always: false,
    fields: [
      { id: 'ref_method',   label: 'Method', type: 'select', configKey: 'method', default: 'facerestore', options: [
        { value: 'facerestore', label: 'Face Restore — GFPGAN / CodeFormer (recommended)' },
        { value: 'img2img',     label: 'Img2Img Pass — no extra nodes required' },
        { value: 'adetailer',   label: 'ADetailer — requires ComfyUI-Impact-Pack' },
      ]},
      { id: 'ref_targets',  label: 'Fix Targets', type: 'select', configKey: 'targets', default: 'faces_hands', options: [
        { value: 'faces_hands', label: 'Faces + Hands' },
        { value: 'faces',       label: 'Faces only' },
        { value: 'hands',       label: 'Hands only' },
      ]},
      { id: 'ref_fr_model', label: 'Face Restore Model', type: 'select', configKey: 'fr_model', default: 'GFPGANv1.4.pth', options: [
        { value: 'GFPGANv1.4.pth',  label: 'GFPGAN v1.4 — natural, best for photos' },
        { value: 'codeformer.pth',   label: 'CodeFormer — sharper, more stylized' },
        { value: 'GFPGANv1.3.pth',  label: 'GFPGAN v1.3 — softer restoration' },
      ]},
      { id: 'ref_denoise',  label: 'Correction Strength', type: 'slider', configKey: 'denoise', min: 0.15, max: 0.6, default: 0.35, step: 0.05, hint: 'Lower = preserve original · Higher = more aggressive correction' },
      { id: 'ref_steps',    label: 'Steps',               type: 'slider', configKey: 'steps',   min: 10,  max: 40, default: 20, step: 1 },
      { id: 'refine_cn_strength', label: 'Hold Composition', type: 'slider', configKey: 'refine_cn_strength', min: 0, max: 1.0, default: 0.3, step: 0.05, optional: true, hint: 'How tightly refine stays locked to the concept’s composition (canny ControlNet anchor, img2img method only). 0 = free to drift · 0.3 = gentle hold · 0.7+ = rigidly preserve the original framing. Raise it if refine is wandering away from your composition.', advanced: true },
      { id: 'refine_seed',  label: 'Seed', type: 'text', configKey: 'seed', optional: true, advanced: true, placeholder: 'blank = random', hint: 'Lock a seed so re-running refine is reproducible — change one input at a time and see its exact effect. Shown on each result; click to lock.' },
      { id: 'ref_model',    label: 'Checkpoint (img2img / ADetailer)', type: 'model-select', configKey: 'model', modelType: 'checkpoints' },
    ],
  },
  {
    id: 'mesh',
    label: '3D Form',
    subtitle: 'Convert your concept into a 3D model — bring your character into a game engine or Blender',
    color: '#34d399',
    dataOut: 'MESH',
    always: false,
    fields: [
      { id: 'mesh_method',   label: 'Backend',        type: 'select', configKey: 'method',          default: 'triposr', options: [
        { value: 'triposr',   label: 'TripoSR — fast, Apple Silicon ✓ (install in Setup)' },
        { value: 'hunyuan3d', label: 'Hunyuan3D — higher quality, Apple Silicon ✓ (install in Setup)' },
        { value: 'comfy3d',   label: 'Comfy3D / TRELLIS — CUDA only (NVIDIA GPU required)' },
      ]},
      { id: 'mesh_rembg',    label: 'Remove Background', type: 'select', configKey: 'remove_bg', default: 'yes', options: [
        { value: 'yes', label: 'Yes — isolate subject on white (recommended for clean 3D)' },
        { value: 'no',  label: 'No — use image as-is' },
      ], hint: 'Removes the background before 3D reconstruction — significantly improves quality' },
      { id: 'mesh_import',   label: 'Start from Image', type: 'image', slot: 'import', optional: true, hint: 'Skip Concept — upload an image here to generate mesh directly from it' },
      { id: 'mesh_steps',    label: 'Steps',          type: 'slider', configKey: 'steps',          min: 20, max: 75, default: 50, step: 5 },
      { id: 'mesh_guidance', label: 'Guidance Scale', type: 'slider', configKey: 'guidance_scale', min: 1,  max: 15, default: 7,  step: 0.5 },
      { id: 'mesh_res',      label: 'Resolution',     type: 'slider', configKey: 'resolution',     min: 128, max: 512, default: 256, step: 64, hint: 'TripoSR: mesh detail level. Higher = more detail, slower.' },
    ],
  },
  {
    id: 'texture',
    label: 'Surface Detail',
    subtitle: 'Paint your materials onto the 3D form — bring your textures and references directly',
    color: '#fb923c',
    dataOut: 'MESH',
    always: false,
    fields: [
      { id: 'tex_prompt',  label: 'Material Description', type: 'textarea', configKey: 'prompt',   rows: 2, placeholder: 'Weathered iron armor, rust on shoulders, engraved runes on chest plate — describe the surface you want' },
      { id: 'tex_primary', label: 'Your Material Reference', type: 'multi-image', slot: 'direction',   optional: true, hint: 'Drop your own material/texture photos — overall style reference, multiple blended' },
      { id: 'tex_zone1',   label: 'Front / Face Reference', type: 'multi-image', slot: 'zone1',        optional: true, hint: 'Your reference for front-facing surfaces — multiple blended' },
      { id: 'tex_zone2',   label: 'Back / Top Reference',   type: 'multi-image', slot: 'zone2',        optional: true, hint: 'Your reference for back and upper surfaces — multiple blended' },
      { id: 'tex_zone3',   label: 'Detail / Accent Reference', type: 'multi-image', slot: 'zone3',     optional: true, hint: 'Your close-up detail references — multiple blended' },
      { id: 'tex_res',     label: 'Texture Resolution',  type: 'select',   configKey: 'resolution',  default: '1024', options: [
        { value: '512',  label: '512 — fast bake' },
        { value: '1024', label: '1024 — standard' },
        { value: '2048', label: '2048 — high detail' },
      ]},
      { id: 'tex_steps', label: 'Steps', type: 'slider', configKey: 'steps', min: 15, max: 50, default: 30, step: 1 },
    ],
  },
  {
    id: 'lighting',
    label: 'Mood & Atmosphere',
    subtitle: 'Set the emotional lighting of your scene — or bring your own lit reference',
    color: '#a78bfa',
    dataOut: 'IMAGE',
    always: false,
    fields: [
      { id: 'light_import',  label: 'Your Image to Relight', type: 'multi-image', slot: 'import', optional: true, hint: 'Drop in your own image to set the lighting from here — skip concept entirely' },
      { id: 'light_method', label: 'Method',          type: 'select', configKey: 'method',    default: 'img2img', options: [
        { value: 'img2img',  label: 'Img2Img (works with any model)' },
        { value: 'iclight',  label: 'IC-Light (requires SD1.5 + ic-light unet)' },
      ]},
      { id: 'light_dir',    label: 'Light Direction', type: 'select', configKey: 'light_dir', default: 'natural', options: [
        { value: 'natural',     label: 'Natural / Daylight' },
        { value: 'dramatic',    label: 'Dramatic Side Light' },
        { value: 'golden_hour', label: 'Golden Hour' },
        { value: 'night',       label: 'Night / Moonlit' },
        { value: 'studio',      label: 'Studio 3-Point' },
        { value: 'backlit',     label: 'Backlit / Rim Light' },
        { value: 'overcast',    label: 'Overcast / Soft Fill' },
        { value: 'neon',        label: 'Neon / Colored Lights' },
      ]},
      { id: 'light_denoise', label: 'Strength',       type: 'slider', configKey: 'denoise',   min: 0.05, max: 0.6, default: 0.20, step: 0.05 },
      { id: 'light_ref',     label: 'BG Reference',   type: 'multi-image', slot: 'direction',      optional: true, hint: 'IC-Light fbc: background photo for environment-matched relighting — multiple blended' },
      { id: 'light_prompt',  label: 'Extra Prompt',   type: 'text',   configKey: 'prompt',    default: '', placeholder: 'cinematic still, photorealistic', optional: true },
    ],
  },
  {
    id: 'composite',
    label: 'Scene Assembly',
    subtitle: 'Drop in your characters, props, and VFX elements — the AI matches lighting and style',
    color: '#fb923c',
    dataOut: 'IMAGE',
    always: false,
    fields: [
      { id: 'comp_element',  label: 'Your Element to Place', type: 'image', slot: 'zone1', hint: 'Your character, prop, VFX sim (fire, smoke, particles), or Houdini/Blender render. PNG with alpha preferred.' },
      { id: 'comp_blend',    label: 'Blend Mode',       type: 'select', configKey: 'blend_mode', default: 'normal', options: [
        { value: 'normal',   label: 'Normal — straight alpha composite (characters, props)' },
        { value: 'screen',   label: 'Screen — fire, smoke, glow, light rays' },
        { value: 'add',      label: 'Additive — particles, sparks, energy, streaks' },
        { value: 'overlay',  label: 'Overlay — color + contrast blend' },
        { value: 'multiply', label: 'Multiply — shadows, grunge, darkening' },
      ]},
      { id: 'comp_opacity',  label: 'Opacity',          type: 'slider', configKey: 'opacity',    min: 0.05, max: 1.0, default: 1.0, step: 0.05 },
      { id: 'comp_method',   label: 'Method',           type: 'select', configKey: 'method',  default: 'harmonize', options: [
        { value: 'blend',     label: 'Blend only — fast, no diffusion (VFX / additive elements)' },
        { value: 'harmonize', label: 'Harmonize — AI coherence pass to match lighting and style' },
        { value: 'inpaint',   label: 'Inpaint — AI fills around the element edges' },
      ]},
      { id: 'comp_strength', label: 'Harmonize Strength', type: 'slider', configKey: 'denoise', min: 0.05, max: 0.5, default: 0.25, step: 0.05,
        hint: '0.1 = subtle blend · 0.4 = aggressive style matching' },
      { id: 'comp_prompt',   label: 'Blend Prompt',     type: 'text',   configKey: 'prompt',  default: '', placeholder: 'matching lighting, same art style, seamless', optional: true },
    ],
  },
  {
    id: 'render',
    label: 'Final Look',
    subtitle: 'Upscale to full resolution and sharpen every detail — the finishing pass',
    color: '#f472b6',
    dataOut: 'IMAGE',
    always: false,
    defaultOn: true,
    fields: [
      { id: 'render_import', label: 'Your Image (optional)', type: 'multi-image', slot: 'import', optional: true, hint: 'Drop your own image here to start Final Look from scratch — skips all earlier stages. If left empty, uses the upstream stage output.' },
      { id: 'render_style',  label: 'Film / Art Style',  type: 'select', configKey: 'style_preset', default: '', optional: true, options: [
        { value: '',          label: 'Inherit from Story Brief / Concept' },
        { value: '3d_render', label: '3D Cinematic' },
        { value: 'realistic', label: 'Live Action Film' },
        { value: 'painterly', label: 'Film Concept Art' },
        { value: 'stylized',  label: 'Game Cinematic' },
        { value: 'anime',     label: 'Animated Feature' },
      ], hint: 'Only needed when generating from Story Brief directly (no Concept stage)' },
      { id: 'render_method', label: 'Method', type: 'select', configKey: 'render_method', default: 'hires_fix', options: [
        { value: 'hires_fix', label: 'Hires Fix — upscale then diffusion detail pass (recommended)' },
        { value: 'resize',    label: 'Simple Resize — fast, no AI, just makes it bigger' },
        { value: 'esrgan',    label: 'AI Upscale — Real-ESRGAN texture enhancement' },
      ], hint: 'Hires Fix re-runs diffusion at the larger size, adding detail that wasn\'t visible at 1024px.' },
      { id: 'scale',         label: 'Output Size',        type: 'select',          configKey: 'scale',          default: '2', options: [
        { value: '2', label: '2× — 2048px wide' },
        { value: '4', label: '4× — 4096px wide' },
      ]},
      { id: 'hires_denoise', label: 'Detail Strength',    type: 'slider',          configKey: 'hires_denoise',  min: 0.1, max: 0.65, default: 0.35, step: 0.05, hint: '0.2–0.3 = subtle sharpening · 0.35–0.45 = adds clear detail · 0.5+ = noticeably different at high res' },
      { id: 'hires_steps',   label: 'Detail Steps',       type: 'slider',          configKey: 'steps',          min: 10, max: 35, default: 25, step: 1 },
      { id: 'render_seed',   label: 'Seed', type: 'text', configKey: 'seed', optional: true, advanced: true, placeholder: 'blank = random', hint: 'Lock a seed so re-running render is reproducible — change one input at a time and see its exact effect. Shown on each result; click to lock.' },
      { id: 'render_ckpt',   label: 'Model',              type: 'model-select',    configKey: 'checkpoint',     modelType: 'checkpoints' },
      { id: 'upscaler',      label: 'Upscaler Model',     type: 'upscaler-select', configKey: 'upscaler',       optional: true, hint: 'Only needed for AI Upscale method.' },
    ],
  },
  {
    id: 'audio',
    label: 'Audio',
    subtitle: 'Generate audio + lip-sync in one step — attach audio and the character animates automatically',
    color: '#e879f9',
    dataOut: 'VIDEO',
    always: false,
    fields: [
      { id: 'aud_prompt',   label: 'Audio Description',   type: 'textarea', configKey: 'prompt',     rows: 3, placeholder: 'Dark orchestral score, rising tension, distant thunder and wind, cinematic impact hit...\n(Leave blank to auto-derive from Script mood)' },
      { id: 'aud_type',     label: 'Audio Type',          type: 'select',   configKey: 'audio_type', default: 'music', options: [
        { value: 'music',   label: 'Music — full score / soundtrack' },
        { value: 'sfx',     label: 'Sound Effects — foley, impacts' },
        { value: 'ambient', label: 'Ambient — environmental atmosphere' },
        { value: 'voice',   label: 'Voice — dialogue via ElevenLabs' },
        { value: 'mixed',   label: 'Mixed — music + SFX combined' },
      ]},
      { id: 'aud_ref',      label: 'Reference Audio',     type: 'audio',    slot: 'import',          optional: true, hint: 'Upload a reference track to match its mood or style' },
      { id: 'aud_duration', label: 'Duration (seconds)',  type: 'slider',   configKey: 'duration',   min: 5, max: 60, default: 10, step: 5, hint: 'Match to your sequence length' },
      { id: 'aud_model',    label: 'Audio Model',         type: 'select',   configKey: 'model',      default: 'facebook/musicgen-small', options: [
        { value: 'facebook/musicgen-small',  label: 'MusicGen Small — fast' },
        { value: 'facebook/musicgen-medium', label: 'MusicGen Medium — balanced' },
        { value: 'facebook/musicgen-large',  label: 'MusicGen Large — best quality' },
        { value: 'facebook/audiogen-medium', label: 'AudioGen — great for SFX' },
      ]},
      { id: 'ls_enable',   label: 'Lip Sync',             type: 'select',   configKey: 'lipsync_enabled', default: 'auto', options: [
        { value: 'auto',  label: 'Auto — runs if an upstream character image is detected' },
        { value: 'yes',   label: 'Always on — force lip sync pass' },
        { value: 'no',    label: 'Off — audio only, skip lip sync' },
      ], hint: 'When enabled, the upstream character image is animated to match the audio' },
      { id: 'ls_method',   label: 'Lip Sync Method',      type: 'select',   configKey: 'method',          default: 'sadtalker', options: [
        { value: 'sadtalker', label: 'SadTalker — full face + head animation' },
        { value: 'wav2lip',   label: 'Wav2Lip — lips only, faster' },
      ]},
      { id: 'ls_expr',     label: 'Expression Scale',     type: 'slider',   configKey: 'expression_scale', min: 0.0, max: 2.0, default: 1.0, step: 0.1, hint: '1.0 = natural · 0 = minimal · 2.0 = exaggerated' },
      { id: 'ls_still',    label: 'Head Movement',        type: 'select',   configKey: 'still_mode',       default: 'false', options: [
        { value: 'false', label: 'Natural — head moves with speech' },
        { value: 'true',  label: 'Still — only lips move, locked head' },
      ]},
      { id: 'ls_enhance',  label: 'Face Enhancement',     type: 'select',   configKey: 'face_enhance',     default: 'true', options: [
        { value: 'true',  label: 'On — GFPGAN sharpens face detail' },
        { value: 'false', label: 'Off — raw output, faster' },
      ]},
    ],
  },
  {
    id: 'sequence',
    label: 'Sequence',
    subtitle: 'Animate your scene — motion and story from Story Brief, or describe it here',
    color: '#34d399',
    dataOut: 'VIDEO',
    always: false,
    fields: [
      { id: 'seq_method',  label: 'Method',                   type: 'select',   configKey: 'method', default: 'wan21', options: [
        { value: 'wan21',       label: 'Wan2.1 — animates your concept image, best quality (~3.4 s / clip)' },
        { value: 'animatediff', label: 'AnimateDiff — generates from text prompt, requires SD1.5 checkpoint' },
        { value: 'sdxl_vid',    label: 'SDXL Batch — fast, but frames are independent (no motion flow)' },
      ], hint: 'Wan2.1 actually animates your concept image — Anthropic/AnimateDiff generate new video from text, ignoring the image.' },
      { id: 'seq_clips',   label: 'Number of Clips',          type: 'slider',   configKey: 'num_clips', min: 1, max: 6, default: 3, step: 1, hint: 'Each clip is ~3.4 s (81 frames at 24 fps). 3 clips ≈ 10 s, 6 clips ≈ 20 s. Clips are concatenated into one video.' },
      { id: 'seq_story',   label: 'Shot Description', type: 'textarea', configKey: 'story',  rows: 3, optional: true, placeholder: 'Describe the motion and feel — auto-filled from Story Brief if set. e.g. "slow push toward the figure, warm light..."' },
      { id: 'seq_import',  label: 'Your Image to Animate', type: 'image', slot: 'import', optional: true, hint: 'Start the sequence from your own image — skip all earlier stages' },
      { id: 'seq_motion',  label: 'Motion Style',             type: 'select',   configKey: 'motion_style', default: 'smooth', options: [
        { value: 'smooth',    label: 'Smooth — slow, cinematic movement' },
        { value: 'dynamic',   label: 'Dynamic — faster cuts, more energy' },
        { value: 'static',    label: 'Static — minimal motion, slideshow feel' },
        { value: 'dolly',     label: 'Dolly / Push-in — camera moves toward subject' },
        { value: 'orbit',     label: 'Orbit — camera circles the subject' },
      ]},
      { id: 'seq_fps',     label: 'Frame Rate',               type: 'select',   configKey: 'fps',    default: '24', options: [
        { value: '12', label: '12 fps — stylized, dream-like' },
        { value: '24', label: '24 fps — cinematic standard' },
        { value: '30', label: '30 fps — smooth, broadcast' },
      ]},
      { id: 'seq_frames_n', label: 'Frames per Clip',         type: 'slider',   configKey: 'num_frames', min: 21, max: 161, default: 81, step: 4, hint: 'Wan2.1: must satisfy (frames − 1) ÷ 4 = integer. 81 = ~3.4 s, 121 = ~5 s, 161 = ~6.7 s' },
      { id: 'seq_steps',   label: 'Quality Steps',            type: 'slider',   configKey: 'steps',  min: 10, max: 30, default: 20, step: 1 },
      { id: 'sequence_seed', label: 'Seed', type: 'text', configKey: 'seed', optional: true, advanced: true, placeholder: 'blank = random', hint: 'Lock a seed so re-running the sequence is reproducible — same seed + same start image = the same motion. Shown on each result; click to lock. (Multi-clip runs re-roll per clip.)' },
    ],
  },
  {
    id: 'marketing',
    label: 'Marketing',
    subtitle: 'Turn final renders into brand-ready assets — social media, posters, product placement',
    color: '#f59e0b',
    dataOut: 'IMAGE',
    always: false,
    fields: [
      { id: 'mkt_mode',     label: 'Output Type',          type: 'select', configKey: 'marketing_mode', default: 'social', options: [
        { value: 'social',     label: 'Social Export — resize + crop to platform dimensions' },
        { value: 'poster',     label: 'Brand Poster — AI-enhanced layout with tagline' },
        { value: 'placement',  label: 'Product Placement — composite into a scene or mockup' },
        { value: 'trailer',    label: 'Trailer — cinematic edit with motion and titles' },
      ]},
      { id: 'mkt_platform', label: 'Platform',             type: 'select', configKey: 'platform', default: 'instagram_post', options: [
        { value: 'instagram_post',  label: 'Instagram Post — 1080×1080' },
        { value: 'instagram_story', label: 'Instagram Story / TikTok — 1080×1920' },
        { value: 'youtube',         label: 'YouTube Thumbnail — 1280×720' },
        { value: 'x_twitter',       label: 'X / Twitter — 1600×900' },
        { value: 'linkedin',        label: 'LinkedIn — 1200×627' },
      ], hint: 'Used for Social Export mode — sets the output canvas size' },
      { id: 'mkt_tagline',  label: 'Tagline / Copy',       type: 'text',   configKey: 'tagline',         default: '', placeholder: 'The future is now. Coming 2025.', optional: true },
      { id: 'mkt_prompt',   label: 'Style Prompt',         type: 'textarea', configKey: 'style_prompt',  rows: 2, placeholder: 'Bold minimalist design, dark luxury brand feel, high contrast...', optional: true, hint: 'Art direction for the Brand Poster or Product Placement render' },
      { id: 'mkt_scene',    label: 'Placement Scene',      type: 'multi-image', slot: 'zone1',           optional: true, hint: 'Upload a mockup or environment photo — your render will be composited into it (Product Placement mode)' },
      { id: 'mkt_import',   label: 'Override Input',       type: 'multi-image', slot: 'import',          optional: true, hint: 'Skip pipeline output — use this image as the source instead' },
      { id: 'mkt_model',    label: 'Model (Poster / Placement)', type: 'model-select', configKey: 'checkpoint', modelType: 'checkpoints', optional: true },
    ],
  },
]

const KNOWN_MODELS = {
  'sd_xl_base_1.0.safetensors':      { label: 'SDXL Base',     note: 'Best all-around — photorealistic, high resolution' },
  'sd_xl_refiner_1.0.safetensors':   { label: 'SDXL Refiner',  note: 'Pair with SDXL Base to sharpen final details' },
  'v1-5-pruned-emaonly.safetensors': { label: 'SD 1.5',        note: 'Faster — good for stylized or illustrative images' },
  'dreamshaper_8.safetensors':       { label: 'DreamShaper 8', note: 'Excellent for concept art and illustrations' },
  'realvisxl_v4.safetensors':        { label: 'RealVisXL v4',  note: 'Best for photorealistic portraits and scenes' },
  'juggernautXL.safetensors':        { label: 'Juggernaut XL', note: 'High-detail renders, great for architecture' },
}

const KNOWN_UPSCALERS = {
  'RealESRGAN_x4plus.pth':          { label: 'RealESRGAN 4×',    note: 'Best all-around upscaler for photos' },
  'RealESRGAN_x4plus_anime_6B.pth': { label: 'RealESRGAN Anime', note: 'Optimized for illustrated / anime style' },
  'ESRGAN_4x.pth':                  { label: 'ESRGAN 4×',        note: 'Classic, widely compatible' },
  '4x-UltraSharp.pth':              { label: 'UltraSharp 4×',    note: 'Sharpest results for photos' },
}

// ── Canvas layout ─────────────────────────────────────────────────────────────

const CW        = 320   // card width
const CGAP      = 120   // horizontal gap between cards (connector space)
const CSTEP     = CW + CGAP
const CX0       = 100   // left margin
const CY        = 100   // card top y
const CONN_DY   = 26    // y offset from card top to connection handle (header center)

const cardX = (i) => CX0 + i * CSTEP
const connFromX = (i) => cardX(i) + CW
const connToX   = (i) => cardX(i)   // "to" is the left edge of card i

// ── Styles ────────────────────────────────────────────────────────────────────

const S = {
  input: {
    background: 'var(--c-input-bg)',
    border: '1px solid var(--c-input-border)',
    borderRadius: 7, color: 'var(--c-text2)', fontSize: 13, padding: '9px 12px',
    outline: 'none', width: '100%', fontFamily: 'inherit',
    resize: 'vertical', boxSizing: 'border-box', lineHeight: 1.6,
    transition: 'border-color 0.15s',
  },
  select: {
    background: 'var(--c-input-bg)',
    border: '1px solid var(--c-input-border)',
    borderRadius: 7, color: 'var(--c-text2)', fontSize: 13, padding: '9px 32px 9px 12px',
    outline: 'none', width: '100%', fontFamily: 'inherit',
    cursor: 'pointer', appearance: 'none', boxSizing: 'border-box',
    backgroundImage: `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6' fill='none'%3E%3Cpath d='M1 1l4 4 4-4' stroke='%238b90a4' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E")`,
    backgroundRepeat: 'no-repeat', backgroundPosition: 'right 11px center',
  },
  label: {
    fontSize: 11, color: 'var(--c-text4)', marginBottom: 6,
    letterSpacing: '0.05em', fontWeight: 600, textTransform: 'uppercase',
    display: 'flex', alignItems: 'center', gap: 6,
  },
  hint: { fontSize: 12, color: 'var(--c-text5)', marginBottom: 8, lineHeight: 1.55 },
}

// ── Field components ──────────────────────────────────────────────────────────

function ImageDropField({ field, value, onChange }) {
  const [over, setOver]   = useState(false)
  const [hover, setHover] = useState(false)
  const ref  = useRef()
  const name = value ? value.split('/').pop().split('_').slice(2).join('_') || value : null

  const borderColor = over ? '#3d6de8' : hover ? 'var(--c-input-border)' : 'var(--c-drop-border)'
  const borderStyle = over || hover ? 'solid' : 'dashed'
  const bgColor     = over ? 'rgba(61,109,232,0.07)' : hover ? 'var(--c-drop-hover)' : 'var(--c-input-bg)'

  return (
    <div>
      <div style={S.label}>
        {field.label}
        {field.optional && <span style={{ color: 'var(--c-text6)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}> optional</span>}
      </div>
      {field.hint && <div style={S.hint}>{field.hint}</div>}
      <div
        onClick={() => ref.current?.click()}
        onMouseEnter={() => setHover(true)}
        onMouseLeave={() => setHover(false)}
        onDragOver={e => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={e => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) onChange(f) }}
        style={{
          border: `1.5px ${borderStyle} ${borderColor}`,
          borderRadius: 8, cursor: 'pointer',
          background: bgColor,
          transition: 'all 0.15s',
          padding: name ? '10px 14px' : '16px 14px',
          minHeight: name ? 44 : 68,
          display: 'flex',
          flexDirection: name ? 'row' : 'column',
          alignItems: 'center',
          justifyContent: name ? 'flex-start' : 'center',
          gap: name ? 8 : 5,
          textAlign: 'center',
          boxShadow: over ? `0 0 0 3px rgba(61,109,232,0.12)` : 'none',
        }}
      >
        <input ref={ref} type="file" accept=".png,.jpg,.jpeg,.webp,.tif,.tiff,.exr"
          style={{ display: 'none' }}
          onChange={e => e.target.files[0] && onChange(e.target.files[0])} />
        {name ? (
          <>
            <span style={{ color: '#34d399', fontSize: 15, flexShrink: 0 }}>✓</span>
            <span style={{ fontSize: 12, color: 'var(--c-text2)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1, minWidth: 0 }}>{name}</span>
            <span
              style={{ fontSize: 12, cursor: 'pointer', flexShrink: 0, color: 'var(--c-text5)', transition: 'color 0.15s', padding: '2px 6px', borderRadius: 5, background: hover ? 'rgba(248,113,113,0.1)' : 'transparent' }}
              onMouseEnter={e => { e.stopPropagation(); e.currentTarget.style.color = '#f87171' }}
              onMouseLeave={e => { e.stopPropagation(); e.currentTarget.style.color = 'var(--c-text5)' }}
              onClick={e => { e.stopPropagation(); onChange(null) }}>✕</span>
          </>
        ) : (
          <>
            <span style={{ fontSize: 22, color: over ? '#3d6de8' : hover ? 'var(--c-text3)' : 'var(--c-text5)', transition: 'color 0.15s', lineHeight: 1 }}>↑</span>
            <div>
              <div style={{ fontSize: 12, fontWeight: 500, color: over ? '#3d6de8' : hover ? 'var(--c-text2)' : 'var(--c-text3)', transition: 'color 0.15s' }}>
                {over ? 'Drop to upload' : <span>Drop or <span style={{ color: '#3d6de8', fontWeight: 700 }}>browse</span></span>}
              </div>
              <div style={{ fontSize: 10, color: 'var(--c-text5)', marginTop: 2 }}>PNG · JPG · WEBP</div>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

function AudioDropField({ field, value, onChange }) {
  const [over, setOver]   = useState(false)
  const [hover, setHover] = useState(false)
  const ref  = useRef()
  const name = value ? value.split('/').pop().split('_').slice(2).join('_') || value : null

  const borderColor = over ? '#e879f9' : hover ? 'var(--c-input-border)' : 'var(--c-drop-border)'
  const borderStyle = over || hover ? 'solid' : 'dashed'
  const bgColor     = over ? 'rgba(232,121,249,0.07)' : hover ? 'var(--c-drop-hover)' : 'var(--c-input-bg)'

  return (
    <div>
      <div style={S.label}>
        {field.label}
        {field.optional && <span style={{ color: 'var(--c-text6)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}> optional</span>}
      </div>
      {field.hint && <div style={S.hint}>{field.hint}</div>}
      <div
        onClick={() => ref.current?.click()}
        onMouseEnter={() => setHover(true)}
        onMouseLeave={() => setHover(false)}
        onDragOver={e => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={e => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) onChange(f) }}
        style={{
          border: `1.5px ${borderStyle} ${borderColor}`,
          borderRadius: 8, cursor: 'pointer',
          background: bgColor,
          transition: 'all 0.15s',
          padding: name ? '10px 14px' : '16px 14px',
          minHeight: name ? 44 : 68,
          display: 'flex',
          flexDirection: name ? 'row' : 'column',
          alignItems: 'center',
          justifyContent: name ? 'flex-start' : 'center',
          gap: name ? 8 : 5,
          textAlign: 'center',
          boxShadow: over ? `0 0 0 3px rgba(232,121,249,0.12)` : 'none',
        }}
      >
        <input ref={ref} type="file" accept=".mp3,.wav,.ogg,.flac,.aac,.m4a"
          style={{ display: 'none' }}
          onChange={e => e.target.files[0] && onChange(e.target.files[0])} />
        {name ? (
          <>
            <span style={{ color: '#e879f9', fontSize: 15, flexShrink: 0 }}>♪</span>
            <span style={{ fontSize: 12, color: 'var(--c-text2)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1, minWidth: 0 }}>{name}</span>
            <span
              style={{ fontSize: 12, cursor: 'pointer', flexShrink: 0, color: 'var(--c-text5)', transition: 'color 0.15s', padding: '2px 6px', borderRadius: 5 }}
              onMouseEnter={e => { e.stopPropagation(); e.currentTarget.style.color = '#f87171' }}
              onMouseLeave={e => { e.stopPropagation(); e.currentTarget.style.color = 'var(--c-text5)' }}
              onClick={e => { e.stopPropagation(); onChange(null) }}>✕</span>
          </>
        ) : (
          <>
            <span style={{ fontSize: 22, color: over ? '#e879f9' : hover ? 'var(--c-text3)' : 'var(--c-text5)', transition: 'color 0.15s', lineHeight: 1 }}>♪</span>
            <div>
              <div style={{ fontSize: 12, fontWeight: 500, color: over ? '#e879f9' : hover ? 'var(--c-text2)' : 'var(--c-text3)', transition: 'color 0.15s' }}>
                {over ? 'Drop to upload' : <span>Drop or <span style={{ color: '#3d6de8', fontWeight: 700 }}>browse</span></span>}
              </div>
              <div style={{ fontSize: 10, color: 'var(--c-text5)', marginTop: 2 }}>MP3 · WAV · OGG</div>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

function MultiImageDropField({ field, value = [], onChange, onAddFile }) {
  const [over, setOver]     = useState(false)
  const [hover, setHover]   = useState(false)
  const [busy, setBusy]     = useState(false)
  const [err,  setErr]      = useState(null)
  const fileRef = useRef()
  const valueRef = useRef(value)
  useEffect(() => { valueRef.current = value }, [value])

  const handleFiles = async (files) => {
    setBusy(true)
    setErr(null)
    const added = []
    for (const file of files) {
      try {
        const filename = await onAddFile(file)
        if (filename) added.push({ filename, strength: 0.5 })
        else setErr('Upload returned no filename')
      } catch (e) {
        setErr(e?.message || 'Upload failed')
      }
    }
    if (added.length) onChange([...valueRef.current, ...added])
    setBusy(false)
  }

  const accent = '#3d6de8'
  const borderColor = over ? accent : hover ? 'var(--c-input-border)' : 'var(--c-drop-border)'
  const borderStyle = over || hover ? 'solid' : 'dashed'
  const bgColor     = over ? 'rgba(61,109,232,0.07)' : hover ? 'var(--c-drop-hover)' : 'var(--c-input-bg)'

  return (
    <div>
      <div style={S.label}>
        {field.label}
        {field.optional && <span style={{ color: 'var(--c-text6)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}> optional</span>}
        {value.length > 0 && <span style={{ color: 'var(--c-text5)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}> · {value.length} added</span>}
      </div>
      {field.hint && <div style={S.hint}>{field.hint}</div>}

      <input ref={fileRef} type="file" accept=".png,.jpg,.jpeg,.webp" multiple
        style={{ display: 'none' }}
        onChange={e => {
          const files = Array.from(e.target.files || [])
          e.target.value = ''  // reset BEFORE async work; capture array first
          if (files.length) handleFiles(files)
        }} />

      {/* Drop zone — always clickable to add images */}
      <div
        onClick={() => fileRef.current?.click()}
        onMouseEnter={() => setHover(true)}
        onMouseLeave={() => setHover(false)}
        onDragOver={e => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={e => { e.preventDefault(); setOver(false); handleFiles(e.dataTransfer.files) }}
        style={{
          border: `1.5px ${borderStyle} ${borderColor}`,
          borderRadius: 8, cursor: 'pointer',
          background: bgColor, transition: 'all 0.15s',
          padding: '12px 14px', minHeight: 60,
          display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6,
          textAlign: 'center',
          boxShadow: over ? `0 0 0 3px rgba(61,109,232,0.12)` : 'none',
        }}
      >
        {busy ? (
          <span style={{ fontSize: 12, color: 'var(--c-text4)' }}>Uploading…</span>
        ) : (
          <>
            <span style={{ fontSize: 20, color: over ? accent : hover ? 'var(--c-text3)' : 'var(--c-text5)', lineHeight: 1, transition: 'color 0.15s' }}>↑</span>
            <div>
              <div style={{ fontSize: 12, fontWeight: 500, color: over ? accent : hover ? 'var(--c-text2)' : 'var(--c-text3)', transition: 'color 0.15s' }}>
                {over ? 'Drop to add' : value.length > 0
                  ? <span style={{ color: 'var(--c-text5)' }}>Drag images here</span>
                  : <span>Drop or <span style={{ color: accent, fontWeight: 700 }}>click to browse</span></span>}
              </div>
              <div style={{ fontSize: 10, color: 'var(--c-text5)', marginTop: 2 }}>PNG · JPG · WEBP · select multiple with Shift or Cmd</div>
            </div>
          </>
        )}
      </div>

      {err && <div style={{ marginTop: 6, fontSize: 11, color: '#f87171', padding: '4px 8px', background: 'rgba(248,113,113,0.08)', borderRadius: 5 }}>{err}</div>}

      {/* Uploaded images list */}
      {value.length > 0 && (
        <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 5 }}>
          {value.map((item, idx) => {
            const name = item.filename.replace(/^[^_]+_[^_]+_[^_]+_/, '') || item.filename
            return (
              <div key={idx} style={{
                display: 'flex', alignItems: 'center', gap: 8,
                padding: '7px 10px',
                background: 'var(--c-input-bg)', border: '1px solid var(--c-border-card)',
                borderRadius: 7,
              }}>
                <img src={`${getServerUrl()}/api/file/${item.filename}`} alt=""
                  style={{ width: 34, height: 34, objectFit: 'cover', borderRadius: 5, flexShrink: 0, border: '1px solid var(--c-border-card)' }} />
                <span style={{ fontSize: 11, color: 'var(--c-text3)', flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{name}</span>
                <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
                  <span style={{ fontSize: 10, color: 'var(--c-text5)' }}>blend</span>
                  <input type="range" min={0.05} max={1.0} step={0.05} value={item.strength}
                    onChange={e => onChange(value.map((r, i) => i === idx ? { ...r, strength: parseFloat(e.target.value) } : r))}
                    style={{ width: 54, cursor: 'pointer', accentColor: accent }} />
                  <span style={{ fontSize: 10, color: 'var(--c-text4)', minWidth: 26, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>{Math.round(item.strength * 100)}%</span>
                </div>
                <span style={{ fontSize: 12, cursor: 'pointer', color: 'var(--c-text5)', padding: '2px 5px', borderRadius: 4, flexShrink: 0, transition: 'color 0.15s' }}
                  onMouseEnter={e => e.currentTarget.style.color = '#f87171'}
                  onMouseLeave={e => e.currentTarget.style.color = 'var(--c-text5)'}
                  onClick={() => onChange(value.filter((_, i) => i !== idx))}>✕</span>
              </div>
            )
          })}

          {/* Explicit add-more button shown once images exist */}
          <button
            onClick={() => fileRef.current?.click()}
            disabled={busy}
            style={{
              marginTop: 2, padding: '6px 12px', borderRadius: 7, cursor: 'pointer',
              background: 'transparent', border: `1.5px dashed var(--c-drop-border)`,
              color: accent, fontSize: 12, fontWeight: 600,
              display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 5,
              transition: 'all 0.15s', width: '100%',
            }}
            onMouseEnter={e => { e.currentTarget.style.background = 'rgba(61,109,232,0.07)'; e.currentTarget.style.borderColor = accent }}
            onMouseLeave={e => { e.currentTarget.style.background = 'transparent'; e.currentTarget.style.borderColor = 'var(--c-drop-border)' }}
          >
            <span style={{ fontSize: 16, lineHeight: 1 }}>+</span> Add more images
          </button>
        </div>
      )}
    </div>
  )
}

function SliderField({ field, value, onChange }) {
  const v = value !== undefined ? value : (field.default ?? field.min)
  return (
    <div>
      <div style={{ ...S.label, justifyContent: 'space-between' }}>
        <span>{field.label}</span>
        <span style={{ color: 'var(--c-text2)', fontWeight: 600, fontVariantNumeric: 'tabular-nums', fontSize: 13, textTransform: 'none', letterSpacing: 0 }}>
          {field.zeroLabel && v === 0 ? field.zeroLabel : v}
        </span>
      </div>
      {field.hint && <div style={S.hint}>{field.hint}</div>}
      <input type="range" min={field.min} max={field.max} step={field.step || 1} value={v}
        onChange={e => onChange(field.step && field.step < 1 ? parseFloat(e.target.value) : parseInt(e.target.value))}
        style={{ width: '100%', accentColor: '#60a5fa', cursor: 'pointer', margin: '4px 0', height: 3 }} />
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, color: 'var(--c-text5)', marginTop: 2 }}>
        <span>{field.zeroLabel && field.min === 0 ? field.zeroLabel : field.min}</span><span>{field.max}</span>
      </div>
    </div>
  )
}

function ModelSelectField({ field, value, options, known, onChange }) {
  const sel = value || options[0] || ''
  const k   = known[sel]
  return (
    <div>
      <div style={S.label}>
        {field.label}
        {options.length > 0
          ? <span style={{ color: 'var(--c-text5)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}>{options.length} installed</span>
          : <span style={{ color: '#f87171', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}>not connected</span>}
      </div>
      <select value={sel} onChange={e => onChange(e.target.value)} style={S.select}>
        {options.length === 0 && <option value="">No models found</option>}
        {options.map(m => <option key={m} value={m}>{known[m]?.label ?? m}</option>)}
      </select>
      {k && <div style={{ ...S.hint, marginTop: 6, marginBottom: 0 }}>{k.note}</div>}
    </div>
  )
}

function OutputPreview({ output, isFinal }) {
  if (!output) return null
  return (
    <div style={{ borderRadius: 8, overflow: 'hidden', border: `1px solid ${isFinal ? 'rgba(52,211,153,0.25)' : 'var(--c-border-card)'}` }}>
      {output.type === 'image' && (
        <>
          <img src={output.url} alt="output" style={{ width: '100%', display: 'block' }} />
          <div style={{ padding: '8px 12px', background: 'var(--c-output-bar)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ fontSize: 11, color: 'var(--c-text5)' }}>ComfyUI/output/</span>
            <a href={output.url} target="_blank" rel="noreferrer"
              style={{ fontSize: 12, color: 'var(--c-text4)', textDecoration: 'none' }}>↗ Open</a>
          </div>
        </>
      )}
      {output.type === 'video' && (
        <video src={output.url} controls style={{ width: '100%', display: 'block' }} />
      )}
      {output.type === 'mesh' && (
        <div style={{ padding: '14px', display: 'flex', alignItems: 'center', gap: 10, background: 'var(--c-output-bar)' }}>
          <span style={{ fontSize: 22 }}>◎</span>
          <div style={{ flex: 1 }}>
            <div style={{ fontSize: 13, color: 'var(--c-text2)', fontWeight: 500 }}>{output.filename}</div>
            <div style={{ fontSize: 11, color: 'var(--c-text5)', marginTop: 2 }}>3D mesh — ComfyUI/output/</div>
          </div>
          {output.url && (
            <a href={output.url} download={output.filename} style={{
              fontSize: 11, padding: '5px 10px', borderRadius: 6, textDecoration: 'none',
              background: 'rgba(99,102,241,0.15)', color: '#818cf8',
              border: '1px solid rgba(99,102,241,0.25)', whiteSpace: 'nowrap',
            }}>↓ Download</a>
          )}
        </div>
      )}
      {output.type === 'audio' && (
        <div style={{ padding: '12px 14px', background: 'rgba(232,121,249,0.06)', borderRadius: 8 }}>
          <audio controls src={output.url} style={{ width: '100%', height: 36 }} />
          {output.prompt && <div style={{ fontSize: 11, color: '#6b7280', marginTop: 6, lineHeight: 1.5 }}>{output.prompt}</div>}
        </div>
      )}
      {output.type === 'layout' && output.url && (
        <div>
          <div style={{ fontSize: 10, fontWeight: 700, color: 'var(--c-text5)', letterSpacing: '0.05em', textTransform: 'uppercase', padding: '8px 12px 6px', background: 'var(--c-output-bar)' }}>Auto-generated sketch</div>
          <img src={output.url} alt="composition sketch" style={{ width: '100%', display: 'block' }} />
        </div>
      )}
      {(output.type === 'script' || output.type === 'storyboard') && (
        <div style={{ padding: '12px 14px', background: 'rgba(167,139,250,0.06)', borderRadius: 8, border: '1px solid rgba(167,139,250,0.2)' }}>
          <div style={{ fontSize: 11, fontWeight: 600, color: '#a78bfa', marginBottom: 8, letterSpacing: '0.05em', textTransform: 'uppercase' }}>Story Brief active — propagating to all stages</div>
          {(output.narrative_context?.character || output.story) && (
            <div style={{ fontSize: 13, color: 'var(--c-text2)', lineHeight: 1.6, marginBottom: 6 }}>
              {output.narrative_context?.character || output.story}
            </div>
          )}
          {output.narrative_context?.scene && (
            <div style={{ fontSize: 12, color: 'var(--c-text4)', lineHeight: 1.55, marginBottom: 6 }}>
              {output.narrative_context.scene}
            </div>
          )}
          {(output.narrative_context?.script || output.shots) && (
            <div style={{ fontSize: 11, color: 'var(--c-text5)', lineHeight: 1.55, whiteSpace: 'pre-wrap', borderTop: '1px solid rgba(167,139,250,0.15)', paddingTop: 6, marginTop: 6 }}>
              {output.narrative_context?.script || output.shots}
            </div>
          )}
          <div style={{ fontSize: 11, color: '#9ca3af', marginTop: 8, display: 'flex', gap: 12, flexWrap: 'wrap' }}>
            {(output.narrative_context?.mood   || output.mood)   && <span>Mood: {output.narrative_context?.mood   || output.mood}</span>}
            {(output.narrative_context?.camera_style || output.camera) && <span>Camera: {output.narrative_context?.camera_style || output.camera}</span>}
            {output.sketch_files?.length > 0 && <span>Sketches: {output.sketch_files.length} attached</span>}
          </div>
        </div>
      )}
    </div>
  )
}

// ── App ───────────────────────────────────────────────────────────────────────

export default function App() {
  // ── Pipeline state ─────────────────────────────────────────────────────────
  const [stageEnabled, setStageEnabled] = useState(() => {
    try {
      const saved = JSON.parse(localStorage.getItem('fg_stageEnabled') || '{}')
      const result = {}
      ALL_STAGES.forEach(s => {
        result[s.id] = s.always ? true : (s.id in saved ? saved[s.id] : s.defaultOn || false)
      })
      return result
    } catch {
      const init = {}
      ALL_STAGES.forEach(s => { init[s.id] = s.always || s.defaultOn || false })
      return init
    }
  })
  const [stageLocked,   setStageLocked]   = useState({})
  const [formValues,    setFormValues]    = useState(() => { try { return JSON.parse(localStorage.getItem('fg_formValues') || '{}') } catch { return {} } })
  const [uploads,       setUploads]       = useState({})
  const [stageStatuses, setStageStatuses] = useState({})
  const [stageOutputs,  setStageOutputs]  = useState(() => { try { return JSON.parse(localStorage.getItem('fg_stageOutputs') || '{}') } catch { return {} } })
  const [stageErrors,   setStageErrors]   = useState({})
  const [runId,         setRunId]         = useState(null)
  const [running,       setRunning]       = useState(false)
  const [comfyOk,       setComfyOk]       = useState(null)
  const [serverOk,      setServerOk]      = useState(null)  // backend (8765) reachable?
  const [showSettings,  setShowSettings]  = useState(false)
  const [showSetup,     setShowSetup]     = useState(false)
  const [setupData,     setSetupData]     = useState(null)
  const [setupPath,     setSetupPath]     = useState('')
  const [installTasks,  setInstallTasks]  = useState({})  // reqId → taskId
  const [taskStatuses,  setTaskStatuses]  = useState({})  // reqId → {status,log,progress}
  const [comfyInstallDir, setComfyInstallDir] = useState('~/ComfyUI')
  const [comfyLaunching,  setComfyLaunching]  = useState(false)
  const [serverUrl,     setServerUrlInput] = useState(getServerUrl)
  const [iterations,    setIterations]    = useState(() => { try { return JSON.parse(localStorage.getItem('fg_iterations') || '[]') } catch { return [] } })
  // compareItem: { iterIdx, stageId } — stageId null = show final output of that run
  const [compareItem,   setCompareItem]   = useState(null)
  const [hoveredThumb,  setHoveredThumb]  = useState(null)  // { iterIdx, stageId } for filmstrip hover
  const [iterPrompt,    setIterPrompt]    = useState('')
  const [showHistory,   setShowHistory]   = useState(false)
  const [selectedStageId, setSelectedStageId] = useState(ALL_STAGES[0].id)
  const [isDark,        setIsDark]        = useState(false)
  const [runQueue,      setRunQueue]      = useState([])
  const [promptPreview, setPromptPreview] = useState(null)   // {positive, negative, translated_style, matched_style} | null
  const [promptPreviewLoading, setPromptPreviewLoading] = useState(false)
  const [advancedOpen, setAdvancedOpen] = useState({})
  const [ollamaPullTask, setOllamaPullTask] = useState(null) // {status,progress,log}
  // ── EVAL BLOCK — per-iteration eval reports (removable) ───────────────────
  const [evalReports, setEvalReports] = useState({}) // { [iterationId]: report }
  const pendingEvalNodeRef = useRef(null) // node_id of the concept node in the current run
  // ── END EVAL BLOCK ────────────────────────────────────────────────────────
  const models           = useRef(null)
  const modelsData       = useComfyModels()
  const enabledRef       = useRef(stageEnabled)
  const runOutputsRef    = useRef({})   // accumulates per-stage outputs during a run
  const executePayloadRef = useRef(null)
  const buildPayloadRef   = useRef(null)  // ── EVAL BLOCK (removable)
  const stageCardRefs    = useRef({})
  const cardsRowRef      = useRef(null)
  useEffect(() => { enabledRef.current = stageEnabled }, [stageEnabled])

  const scrollToStage = useCallback((stageId) => {
    const el        = stageCardRefs.current[stageId]
    const container = cardsRowRef.current
    if (!el || !container) return
    const target = el.offsetLeft - (container.clientWidth / 2) + (el.offsetWidth / 2)
    container.scrollTo({ left: Math.max(0, target), behavior: 'smooth' })
  }, [])

  const focusStage = useCallback((allIdx) => {
    setSelectedStageId(ALL_STAGES[allIdx].id)
  }, [])

  useEffect(() => {
    if (iterations.length > 0 && !showHistory) setShowHistory(true)
  }, [iterations.length])

  useEffect(() => { try { localStorage.setItem('fg_iterations', JSON.stringify(iterations)) } catch {} }, [iterations])
  useEffect(() => { try { localStorage.setItem('fg_formValues', JSON.stringify(formValues)) } catch {} }, [formValues])
  useEffect(() => { try { localStorage.setItem('fg_stageEnabled', JSON.stringify(stageEnabled)) } catch {} }, [stageEnabled])
  useEffect(() => { try { localStorage.setItem('fg_stageOutputs', JSON.stringify(stageOutputs)) } catch {} }, [stageOutputs])

  // ── App logic ──────────────────────────────────────────────────────────────
  const checkHealth = useCallback(() => {
    fetch(`${getServerUrl()}/api/health`)
      .then(r => r.json()).then(d => { setServerOk(true); setComfyOk(d.comfy_connected) })
      // A network error means the backend itself isn't reachable — a different problem
      // (and a different fix) than "backend up but ComfyUI off". Keep them distinct so
      // a first-time visitor is told exactly which engine to start.
      .catch(() => { setServerOk(false); setComfyOk(false) })
  }, [])
  useEffect(() => { checkHealth() }, [checkHealth])

  const setField    = (id, v) => setFormValues(fv => ({ ...fv, [id]: v }))
  const toggleStage = (id)    => setStageEnabled(e => ({ ...e, [id]: !e[id] }))
  const toggleLock  = (id)    => setStageLocked(l => ({ ...l, [id]: !l[id] }))

  const loadSetup = async () => {
    try {
      const [checkRes, pathRes] = await Promise.all([
        fetch(`${getServerUrl()}/api/setup/check`),
        fetch(`${getServerUrl()}/api/setup/comfy-path`),
      ])
      const checkData = await checkRes.json()
      const pathData  = await pathRes.json()
      setSetupData(checkData)
      setSetupPath(pathData.path || '')
    } catch (e) {
      console.error('Setup check failed', e)
    }
  }

  const openSetup = () => { setShowSetup(true); loadSetup() }

  const saveComfyPath = async () => {
    try {
      const res  = await fetch(`${getServerUrl()}/api/setup/comfy-path`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: setupPath }),
      })
      const data = await res.json()
      if (data.ok) loadSetup()
      else alert(data.error)
    } catch (e) { alert('Failed to save path') }
  }

  const installReq = async (reqId) => {
    try {
      const res  = await fetch(`${getServerUrl()}/api/setup/install/${reqId}`, { method: 'POST' })
      const data = await res.json()
      if (data.task_id) {
        setInstallTasks(t => ({ ...t, [reqId]: data.task_id }))
        setTaskStatuses(s => ({ ...s, [reqId]: { status: 'running', progress: 0, log: [] } }))
        pollTask(reqId, data.task_id)
      }
    } catch (e) { alert('Install failed: ' + e) }
  }

  const pollTask = (reqId, taskId) => {
    const interval = setInterval(async () => {
      try {
        const res  = await fetch(`${getServerUrl()}/api/setup/task/${taskId}`)
        const data = await res.json()
        setTaskStatuses(s => ({ ...s, [reqId]: data }))
        if (data.status === 'done' || data.status === 'error') {
          clearInterval(interval)
          loadSetup()
        }
      } catch { clearInterval(interval) }
    }, 1500)
  }

  const pullGemma3 = async () => {
    setOllamaPullTask({ status: 'running', progress: 0, log: ['Starting download…'] })
    try {
      const res  = await fetch(`${getServerUrl()}/api/setup/pull-ollama-model`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model: 'gemma3' }),
      })
      const data = await res.json()
      if (!data.task_id) { setOllamaPullTask({ status: 'error', log: ['Server error'] }); return }
      const taskId = data.task_id
      const iv = setInterval(async () => {
        try {
          const r = await fetch(`${getServerUrl()}/api/setup/task/${taskId}`)
          const d = await r.json()
          setOllamaPullTask(d)
          if (d.status === 'done' || d.status === 'error') { clearInterval(iv); loadSetup() }
        } catch { clearInterval(iv) }
      }, 1500)
    } catch (e) { setOllamaPullTask({ status: 'error', log: [String(e)] }) }
  }

  const installComfyUI = async () => {
    try {
      const res  = await fetch(`${getServerUrl()}/api/setup/install-comfyui`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ install_dir: comfyInstallDir }),
      })
      const data = await res.json()
      if (data.task_id) {
        setInstallTasks(t => ({ ...t, __comfyui__: data.task_id }))
        setTaskStatuses(s => ({ ...s, __comfyui__: { status: 'running', progress: 0, log: [] } }))
        pollTask('__comfyui__', data.task_id)
      } else {
        alert(data.error || 'Install failed')
      }
    } catch (e) { alert('Install failed: ' + e) }
  }

  const launchComfyUI = async () => {
    setComfyLaunching(true)
    try {
      const res  = await fetch(`${getServerUrl()}/api/setup/launch-comfyui`, { method: 'POST' })
      const data = await res.json()
      if (data.ok) {
        // Poll health until ComfyUI responds (up to 30 s)
        let attempts = 0
        const check = setInterval(async () => {
          attempts++
          try {
            const h = await fetch(`${getServerUrl()}/api/health`)
            const hd = await h.json()
            if (hd.comfy_connected) { clearInterval(check); setComfyLaunching(false); loadSetup() }
          } catch {}
          if (attempts > 20) { clearInterval(check); setComfyLaunching(false) }
        }, 1500)
      } else {
        alert(data.error || 'Launch failed')
        setComfyLaunching(false)
      }
    } catch (e) { alert('Launch failed: ' + e); setComfyLaunching(false) }
  }

  const uploadFile = async (file, stageId, slot) => {
    const key = `${stageId}_${slot}`
    if (!file) { setUploads(u => { const n = { ...u }; delete n[key]; return n }); return }
    const form = new FormData()
    form.append('file', file)
    form.append('node_id', stageId)
    form.append('slot', slot)
    try {
      const res = await fetch(`${getServerUrl()}/api/upload`, { method: 'POST', body: form })
      const j   = await res.json()
      setUploads(u => ({ ...u, [key]: j.filename }))
    } catch {
      setUploads(u => ({ ...u, [key]: file.name }))
    }
  }

  const uploadRefFile = async (file, stageId) => {
    const form = new FormData()
    form.append('file', file)
    form.append('node_id', stageId)
    form.append('slot', 'ref')
    const res = await fetch(`${getServerUrl()}/api/upload`, { method: 'POST', body: form })
    if (!res.ok) throw new Error(`Upload failed (${res.status})`)
    const j = await res.json()
    if (!j.filename) throw new Error('Server returned no filename')
    return j.filename
  }

  useComfyWS(runId, useCallback((msg) => {
    if (msg.type === 'node_progress') {
      setStageStatuses(s => ({ ...s, [msg.node_id]: 'running' }))
    }
    if (msg.type === 'node_complete') {
      setStageStatuses(s => ({ ...s, [msg.node_id]: 'done' }))
      setStageOutputs(s => ({ ...s, [msg.node_id]: msg.output }))
      if (msg.output) runOutputsRef.current[msg.node_id] = msg.output
      const enabled    = enabledRef.current
      const lastActive = [...ALL_STAGES].reverse().find(s => enabled[s.id])
      if (msg.node_id === lastActive?.id && msg.output?.url) {
        const snapshot = { ...runOutputsRef.current }
        const iterId   = `i${Date.now()}`
        // ── EVAL BLOCK: track which concept node maps to this iteration ──────
        pendingEvalNodeRef.current = { nodeId: msg.node_id, iterId }
        // ── END EVAL BLOCK ────────────────────────────────────────────────────
        setIterations(prev => [...prev, { id: iterId, output: msg.output, label: `Run ${prev.length + 1}`, snapshot }])
      }
    }
    // ── EVAL BLOCK — handle eval_report from server (removable) ──────────────
    if (msg.type === 'eval_report') {
      const pending = pendingEvalNodeRef.current
      setIterations(prev => {
        if (!pending || pending.nodeId !== msg.node_id) return prev
        return prev.map(it => it.id === pending.iterId ? { ...it, evalReport: msg.report } : it)
      })
      // Auto-retry: if server says score is low and retries remain, queue a patched run
      // Auto-retry is surfaced as a button in the eval panel — not fired automatically
      // to avoid race conditions with manual re-runs and confusing iteration history.
    }
    // ── END EVAL BLOCK ────────────────────────────────────────────────────────
    if (msg.type === 'node_error') {
      setStageStatuses(s => ({ ...s, [msg.node_id]: 'error' }))
      setStageErrors(s => ({ ...s, [msg.node_id]: msg.error }))
    }
    if (msg.type === 'node_skipped') {
      // Downstream of a failed stage — couldn't run. Reset so it's clearly not "done".
      setStageStatuses(s => ({ ...s, [msg.node_id]: 'idle' }))
    }
    if (msg.type === 'pipeline_complete' || msg.type === 'pipeline_error') {
      // Partial run (a stage failed): preserve the compounded work that DID complete
      // as a recoverable iteration snapshot — never discard it (no 0→1 reset).
      if (msg.failed && msg.failed.length > 0) {
        const snap = { ...runOutputsRef.current }
        const lastDone = [...ALL_STAGES].reverse().find(s => snap[s.id]?.url)
        if (lastDone) {
          setIterations(prev => [...prev, {
            id: `i${Date.now()}`, output: snap[lastDone.id],
            label: `Run ${prev.length + 1} · partial`, snapshot: snap, partial: true,
          }])
        }
      }
      setRunning(false); setRunId(null)
      runOutputsRef.current = {}
      setRunQueue(prev => {
        const [next, ...rest] = prev
        if (next && executePayloadRef.current) {
          setTimeout(() => executePayloadRef.current(next), 50)
        }
        return rest
      })
    }
  }, []))

  const _buildPayload = (formOverrides = {}, fromStageId = null, pinnedIter = null, pinnedUpToStageId = null, evalPatch = null) => {
    const activeStages = ALL_STAGES.filter(s => stageEnabled[s.id])
    const pinnedStageOrder = pinnedUpToStageId ? ALL_STAGES.findIndex(s => s.id === pinnedUpToStageId) : -1
    const nodes = activeStages.map(stage => {
      const config   = {}
      const nodeData = { directionFile: null, importFile: null, vfxFile: null, zone1File: null, zone2File: null, zone3File: null }
      stage.fields.forEach(field => {
        if (field.configKey) {
          const val      = formOverrides[field.id] ?? formValues[field.id]
          const resolved = (val !== undefined && val !== '') ? val : field.default
          if (resolved !== undefined) {
            if (field.configKey === 'aspect_ratio') {
              const [w, h] = (resolved + '').split('x').map(Number)
              if (w && h) { config.width = w; config.height = h }
            } else {
              config[field.configKey] = resolved
            }
          }
        }
        if (field.type === 'multi-image') {
          const files = formValues[field.id] || []
          if (files.length > 0) {
            if (field.slot) {
              const arrKey = field.slot === 'import'    ? 'importFiles'
                           : field.slot === 'direction' ? 'directionFiles'
                           : field.slot === 'zone1'     ? 'zone1Files'
                           : field.slot === 'zone2'     ? 'zone2Files'
                           : field.slot === 'zone3'     ? 'zone3Files'
                           : 'refFiles'
              nodeData[arrKey] = files
              const singleKey = field.slot === 'import'    ? 'importFile'
                              : field.slot === 'direction' ? 'directionFile'
                              : field.slot === 'zone1'     ? 'zone1File'
                              : field.slot === 'zone2'     ? 'zone2File'
                              : field.slot === 'zone3'     ? 'zone3File'
                              : null
              if (singleKey) nodeData[singleKey] = files[0].filename
            } else {
              nodeData.refFiles = files
            }
          }
        }
        if ((field.type === 'image' || field.type === 'audio') && field.slot) {
          const fname = uploads[`${stage.id}_${field.slot}`]
          if (fname) {
            if      (field.slot === 'direction') nodeData.directionFile = fname
            else if (field.slot === 'vfx')       nodeData.vfxFile       = fname
            else if (field.slot === 'zone1')      nodeData.zone1File     = fname
            else if (field.slot === 'zone2')      nodeData.zone2File     = fname
            else if (field.slot === 'zone3')      nodeData.zone3File     = fname
            else                                  nodeData.importFile    = fname
          }
        }
      })
      const hasImport = nodeData.importFiles?.length > 0 || nodeData.importFile
      let mode = 'generate'
      if (hasImport && config.prompt) mode = 'refine'
      else if (hasImport)             mode = 'import'
      const thisStageOrder = ALL_STAGES.findIndex(s => s.id === stage.id)
      const pinnedOutput = (pinnedIter && pinnedStageOrder >= 0 && thisStageOrder <= pinnedStageOrder)
        ? pinnedIter.snapshot?.[stage.id] || null
        : null
      // ── EVAL PATCH — inject patch into concept node config (removable) ───────
      const patchData = (evalPatch && stage.id === 'concept') ? { _eval_patch: evalPatch } : {}
      // ── END EVAL PATCH ────────────────────────────────────────────────────────
      return { id: stage.id, type: stage.id, data: { mode, config, ...nodeData, ...patchData, output: null, error: null, ...(pinnedOutput ? { pinned_output: pinnedOutput } : {}) } }
    })

    let upstream_seed = {}
    activeStages.forEach(s => {
      if (stageLocked[s.id] && stageOutputs[s.id]) upstream_seed[s.id] = stageOutputs[s.id]
    })
    if (fromStageId) {
      const fromIdx = activeStages.findIndex(s => s.id === fromStageId)
      if (fromIdx > 0) {
        activeStages.slice(0, fromIdx).forEach(s => {
          if (stageOutputs[s.id]) upstream_seed[s.id] = stageOutputs[s.id]
        })
      }
    }
    const edges = []
    for (let i = 0; i < activeStages.length - 1; i++) {
      edges.push({ source: activeStages[i].id, target: activeStages[i + 1].id, sourceHandle: 'IMAGE', targetHandle: 'IMAGE' })
    }
    return { nodes, edges, upstream_seed, activeStages }
  }

  const _executePayload = useCallback(async ({ nodes, edges, upstream_seed, activeStages }) => {
    runOutputsRef.current = { ...upstream_seed }
    setRunning(true)
    const queued = {}
    activeStages.forEach(s => { queued[s.id] = upstream_seed[s.id] ? 'done' : 'queued' })
    setStageStatuses(queued)
    setStageOutputs(prev => {
      const kept = {}
      Object.keys(upstream_seed).forEach(id => { if (prev[id]) kept[id] = prev[id] })
      return kept
    })
    setStageErrors({})
    try {
      const res  = await fetch(`${getServerUrl()}/api/pipeline/run`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ nodes, edges, upstream_seed }),
      })
      const data = await res.json()
      if (data.run_id) setRunId(data.run_id)
      else { setRunning(false); setStageStatuses({}) }
    } catch {
      setRunning(false); setStageStatuses({})
    }
  }, [])

  useEffect(() => { executePayloadRef.current = _executePayload }, [_executePayload])
  // ── EVAL BLOCK (removable) — keep buildPayloadRef current for WS callback ──
  buildPayloadRef.current = _buildPayload

  const runPipeline = (formOverrides = {}, fromStageId = null) => {
    const payload = _buildPayload(formOverrides, fromStageId)
    if (running) {
      setRunQueue(prev => [...prev, payload])
    } else {
      _executePayload(payload)
    }
  }

  // ── EVAL BLOCK (removable) — user-triggered retry of the weak concept stage ──
  // Re-runs FROM concept forward with the eval's corrective patch applied
  // (escalated emphasis on the failed checks + ControlNet boost). Stays manual —
  // auto-retry is deliberately disabled to avoid runaway loops / races.
  const retryConceptWithEval = (evalPatch) => {
    const payload = _buildPayload({}, 'concept', null, null, evalPatch)
    if (running) setRunQueue(prev => [...prev, payload])
    else _executePayload(payload)
  }
  // ── END EVAL BLOCK ──────────────────────────────────────────────────────────

  const pinAndRun = (iter, pinnedStageId) => {
    // Lock all stages up to and including pinnedStageId to their outputs from iter.
    // Stages after pinnedStageId run fresh.
    const payload = _buildPayload({}, null, iter, pinnedStageId)
    setShowHistory(false)
    if (running) {
      setRunQueue(prev => [...prev, payload])
    } else {
      _executePayload(payload)
    }
  }

  const fetchPromptPreview = async () => {
    setPromptPreviewLoading(true)
    setPromptPreview(null)
    try {
      const conceptStage = ALL_STAGES.find(s => s.id === 'concept')
      const config = {}
      conceptStage.fields.forEach(f => {
        if (f.configKey) {
          const val = formValues[f.id]
          const resolved = (val !== undefined && val !== '') ? val : f.default
          if (resolved !== undefined) config[f.configKey] = resolved
        }
      })
      // Collect narrative_context from storyboard output if available
      const storyOut = stageOutputs['storyboard']
      const nc = storyOut?.narrative_context || {}
      const res = await fetch(`${getServerUrl()}/api/preview-prompt`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ config, narrative_context: nc }),
      })
      const data = await res.json()
      setPromptPreview(data)
    } catch { setPromptPreview({ error: 'Could not reach server' }) }
    setPromptPreviewLoading(false)
  }

  const stopPipeline = () => {
    setRunning(false); setRunId(null)
    setStageStatuses(s => {
      const n = { ...s }
      ALL_STAGES.forEach(st => { if (n[st.id] === 'running' || n[st.id] === 'queued') n[st.id] = 'idle' })
      return n
    })
  }

  // Restore a past iteration: set its per-stage outputs and freeze every stage
  // that had an output in that snapshot.
  const restoreIteration = (iter) => {
    if (!iter.snapshot) return
    setStageOutputs(iter.snapshot)
    setStageLocked(prev => {
      const next = { ...prev }
      Object.keys(iter.snapshot).forEach(id => { next[id] = true })
      return next
    })
    setStageStatuses(s => {
      const n = { ...s }
      Object.keys(iter.snapshot).forEach(id => { n[id] = 'done' })
      return n
    })
  }

  const saveSettings = () => {
    setServerUrl(serverUrl); setShowSettings(false); setComfyOk(null); setServerOk(null)
    setTimeout(checkHealth, 300)
  }

  const activeStages = ALL_STAGES.filter(s => stageEnabled[s.id])
  const lastActive   = [...activeStages].reverse()[0]

  // ── Render ─────────────────────────────────────────────────────────────────
  return (
    <div data-theme={isDark ? 'dark' : 'light'} style={{ position: 'fixed', inset: 0, background: 'var(--c-bg)', fontFamily: "'Inter', system-ui, sans-serif", color: 'var(--c-text2)', overflow: 'hidden' }}>
      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
        @keyframes pulse { 0%,100%{opacity:1;transform:scale(1)} 50%{opacity:0.45;transform:scale(0.7)} }
        @keyframes flowDash { to { stroke-dashoffset: -12 } }
        * { box-sizing: border-box; }

        [data-theme="dark"] {
          --c-bg: #1a1c24;
          --c-topbar: #13151e;
          --c-sidebar: #1e2130;
          --c-main: #252835;
          --c-card: #2d3044;
          --c-modal: #252835;
          --c-input-bg: rgba(255,255,255,0.05);
          --c-input-border: rgba(255,255,255,0.1);
          --c-border: rgba(255,255,255,0.05);
          --c-border-card: rgba(255,255,255,0.07);
          --c-border-inner: rgba(255,255,255,0.06);
          --c-text1: #e8ebf4;
          --c-text2: #dde1ef;
          --c-text3: #bcc1d4;
          --c-text4: #8b90a4;
          --c-text5: #636880;
          --c-text6: #454860;
          --c-glass: rgba(255,255,255,0.05);
          --c-glass-border: rgba(255,255,255,0.08);
          --c-glass-hover: rgba(255,255,255,0.08);
          --c-drop-border: rgba(255,255,255,0.1);
          --c-drop-bg: rgba(255,255,255,0.02);
          --c-drop-hover: rgba(255,255,255,0.05);
          --c-on-bg: rgba(255,255,255,0.08);
          --c-on-border: rgba(255,255,255,0.15);
          --c-on-text: #dde1ef;
          --c-off-text: #454860;
          --c-run: #3d6de8;
          --c-run-text: #ffffff;
          --c-sticky: rgba(30,33,48,0.98);
          --c-sticky-sidebar: rgba(19,21,30,0.6);
          --c-iter-bg: rgba(255,255,255,0.03);
          --c-iter-btn: rgba(255,255,255,0.05);
          --c-iter-btn-hover: rgba(255,255,255,0.08);
          --c-placeholder: #454860;
          --c-scroll: rgba(255,255,255,0.1);
          --c-range-track: rgba(255,255,255,0.12);
          --c-range-thumb: #8b90a4;
          --c-select-option-bg: #2d3044;
          --c-focus-border: rgba(255,255,255,0.25);
          --c-flow-divider: rgba(255,255,255,0.12);
          --c-flow-disabled: rgba(255,255,255,0.04);
          --c-flow-text-enabled: #bcc1d4;
          --c-shadow-card: 0 2px 8px rgba(0,0,0,0.3);
          --c-shadow-card-hover: 0 4px 24px rgba(0,0,0,0.35);
          --c-shadow-modal: 0 16px 60px rgba(0,0,0,0.6);
          --c-shadow-popover: 0 8px 40px rgba(0,0,0,0.5);
          --c-overlay: rgba(0,0,0,0.6);
          --c-disabled-bg: rgba(255,255,255,0.06);
          --c-disabled-text: #636880;
          --c-progress-track: rgba(255,255,255,0.08);
          --c-log-bg: rgba(0,0,0,0.2);
          --c-req-bg: rgba(255,255,255,0.02);
          --c-req-border: rgba(255,255,255,0.07);
          --c-output-bar: rgba(0,0,0,0.2);
          --c-topbar-border: rgba(255,255,255,0.05);
        }

        [data-theme="light"] {
          --c-bg: #f0f2f8;
          --c-topbar: #ffffff;
          --c-sidebar: #ffffff;
          --c-main: #eceef5;
          --c-card: #ffffff;
          --c-modal: #ffffff;
          --c-input-bg: #ffffff;
          --c-input-border: rgba(0,0,0,0.13);
          --c-border: rgba(0,0,0,0.08);
          --c-border-card: rgba(0,0,0,0.09);
          --c-border-inner: rgba(0,0,0,0.07);
          --c-text1: #111827;
          --c-text2: #1f2937;
          --c-text3: #374151;
          --c-text4: #6b7280;
          --c-text5: #9ca3af;
          --c-text6: #c4c9d4;
          --c-glass: rgba(0,0,0,0.04);
          --c-glass-border: rgba(0,0,0,0.1);
          --c-glass-hover: rgba(0,0,0,0.06);
          --c-drop-border: rgba(0,0,0,0.14);
          --c-drop-bg: rgba(0,0,0,0.01);
          --c-drop-hover: rgba(0,0,0,0.03);
          --c-on-bg: rgba(0,0,0,0.06);
          --c-on-border: rgba(0,0,0,0.12);
          --c-on-text: #374151;
          --c-off-text: #9ca3af;
          --c-run: #111827;
          --c-run-text: #ffffff;
          --c-sticky: rgba(255,255,255,0.98);
          --c-sticky-sidebar: rgba(255,255,255,0.97);
          --c-iter-bg: rgba(0,0,0,0.03);
          --c-iter-btn: #ffffff;
          --c-iter-btn-hover: rgba(0,0,0,0.03);
          --c-placeholder: #c4c9d4;
          --c-scroll: rgba(0,0,0,0.12);
          --c-range-track: rgba(0,0,0,0.12);
          --c-range-thumb: #374151;
          --c-select-option-bg: #ffffff;
          --c-focus-border: rgba(0,0,0,0.3);
          --c-flow-divider: rgba(0,0,0,0.15);
          --c-flow-disabled: rgba(0,0,0,0.05);
          --c-flow-text-enabled: #4b5563;
          --c-shadow-card: 0 1px 4px rgba(0,0,0,0.07);
          --c-shadow-card-hover: 0 4px 20px rgba(0,0,0,0.1);
          --c-shadow-modal: 0 16px 48px rgba(0,0,0,0.15);
          --c-shadow-popover: 0 8px 32px rgba(0,0,0,0.12);
          --c-overlay: rgba(0,0,0,0.4);
          --c-disabled-bg: rgba(0,0,0,0.05);
          --c-disabled-text: #9ca3af;
          --c-progress-track: rgba(0,0,0,0.08);
          --c-log-bg: rgba(0,0,0,0.04);
          --c-req-bg: rgba(0,0,0,0.02);
          --c-req-border: rgba(0,0,0,0.07);
          --c-output-bar: #f8f9fb;
          --c-topbar-border: rgba(0,0,0,0.08);
        }

        input:focus, textarea:focus, select:focus {
          border-color: var(--c-focus-border) !important;
          outline: none;
        }
        select option { background: var(--c-select-option-bg); color: var(--c-text2); }
        ::placeholder { color: var(--c-placeholder) !important }
        ::-webkit-scrollbar { width: 5px; height: 5px; background: transparent }
        ::-webkit-scrollbar-thumb { background: var(--c-scroll); border-radius: 4px }
        input[type=range] { -webkit-appearance: none; appearance: none; height: 3px; border-radius: 2px; background: var(--c-range-track); cursor: pointer; }
        input[type=range]::-webkit-slider-thumb { -webkit-appearance: none; width: 14px; height: 14px; border-radius: 50%; background: var(--c-range-thumb); cursor: pointer; box-shadow: 0 1px 4px rgba(0,0,0,0.25); }
        .pipeline-card { transition: box-shadow 0.2s; }
        .pipeline-card:hover { box-shadow: var(--c-shadow-card-hover) !important; }
        .stage-strip::-webkit-scrollbar { display: none; }
        .main-scroll::-webkit-scrollbar { height: 5px; }
      `}</style>

      {/* ── Top bar ──────────────────────────────────────────────────────────── */}
      <div style={{
        position: 'absolute', top: 0, left: 0, right: 0, height: 56,
        background: 'var(--c-topbar)',
        borderBottom: '1px solid var(--c-topbar-border)',
        display: 'flex', alignItems: 'center', padding: '0 20px', gap: 14, zIndex: 50,
      }}>
        <div style={{ fontSize: 15, fontWeight: 700, color: 'var(--c-text1)', letterSpacing: '-0.02em', flexShrink: 0 }}>FrameGen</div>

        <div style={{ flex: 1 }} />

        <button onClick={() => setIsDark(d => !d)}
          style={{
            display: 'flex', alignItems: 'center', gap: 5, flexShrink: 0,
            background: 'var(--c-glass)', border: '1px solid var(--c-glass-border)',
            cursor: 'pointer', padding: '5px 10px', borderRadius: 8,
            color: 'var(--c-text4)', fontSize: 12, fontFamily: 'inherit',
          }}>
          {isDark ? '☀ Light' : '☾ Dark'}
        </button>

        <button onClick={() => setShowHistory(h => !h)}
          style={{
            display: 'flex', alignItems: 'center', gap: 7, flexShrink: 0,
            background: showHistory ? 'rgba(96,165,250,0.15)' : 'var(--c-glass)',
            border: `1px solid ${showHistory ? 'rgba(96,165,250,0.4)' : 'var(--c-glass-border)'}`,
            cursor: 'pointer', padding: '6px 12px', borderRadius: 8,
            color: showHistory ? '#60a5fa' : 'var(--c-text4)', fontSize: 13, fontFamily: 'inherit',
            transition: 'all 0.15s',
          }}>
          {iterations.length > 0
            ? <span style={{ background: '#60a5fa', color: '#fff', fontSize: 10, fontWeight: 700, borderRadius: 10, padding: '1px 6px', letterSpacing: '0.02em' }}>{iterations.length}</span>
            : <span style={{ fontSize: 12, opacity: 0.5 }}>○</span>
          }
          History
        </button>

        <button onClick={openSetup}
          style={{ display: 'flex', alignItems: 'center', gap: 5, flexShrink: 0,
            background: 'var(--c-glass)', border: '1px solid var(--c-glass-border)',
            cursor: 'pointer', padding: '5px 10px', borderRadius: 8,
            color: 'var(--c-text4)', fontSize: 12, fontFamily: 'inherit' }}>
          ⚙ Setup
        </button>
        <button onClick={() => setShowSettings(s => !s)}
          style={{ display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0,
            background: 'var(--c-glass)', border: '1px solid var(--c-glass-border)',
            cursor: 'pointer', padding: '6px 10px', borderRadius: 8,
            color: 'var(--c-text4)', fontSize: 12, fontFamily: 'inherit' }}>
          <div style={{ width: 7, height: 7, borderRadius: '50%', background:
            serverOk === null ? '#6b7280' : serverOk === false ? '#f87171' : comfyOk ? '#34d399' : '#fbbf24' }} />
          <span>{serverOk === null ? '…' : serverOk === false ? 'No engine' : comfyOk ? 'ComfyUI' : 'ComfyUI off'}</span>
        </button>

        {serverOk === false && (
          <div style={{ position: 'fixed', top: 0, left: 0, right: 0, zIndex: 2000,
            display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap',
            background: '#17151f', borderBottom: '1px solid rgba(248,113,113,0.35)',
            color: '#fca5a5', padding: '9px 16px', fontSize: 12.5, fontFamily: 'inherit' }}>
            <span style={{ fontWeight: 600 }}>No engine connected</span>
            <span style={{ opacity: 0.8, color: 'var(--c-text4)' }}>
              FrameGen runs on your machine. Start the backend, then this UI connects automatically:
            </span>
            <code style={{ background: '#00000055', color: '#e5e7eb', padding: '3px 8px', borderRadius: 6, userSelect: 'all' }}>
              curl -fsSL https://raw.githubusercontent.com/irisyon/framegen/main/install.sh | bash
            </code>
            <button onClick={() => setShowSettings(true)}
              style={{ marginLeft: 'auto', background: 'var(--c-glass)', border: '1px solid var(--c-glass-border)',
                color: 'var(--c-text4)', padding: '4px 10px', borderRadius: 6, fontSize: 12, cursor: 'pointer', fontFamily: 'inherit' }}>
              Set Server URL
            </button>
          </div>
        )}
        {running && (
          <button onClick={stopPipeline} style={{ background: 'rgba(248,113,113,0.12)', border: '1px solid rgba(248,113,113,0.3)', color: '#f87171', padding: '7px 16px', borderRadius: 8, fontSize: 13, fontWeight: 600, cursor: 'pointer', fontFamily: 'inherit', flexShrink: 0 }}>Stop</button>
        )}
        <button onClick={() => runPipeline()}
          style={{
            background: '#3d6de8', color: '#fff',
            border: 'none', padding: '8px 22px', borderRadius: 8,
            fontSize: 13, fontWeight: 700, cursor: 'pointer',
            letterSpacing: '-0.01em', fontFamily: 'inherit', flexShrink: 0,
            display: 'flex', alignItems: 'center', gap: 6,
          }}>
          {running ? '◌ Running…' : '▶  Run'}
          {running && runQueue.length > 0 && (
            <span style={{ background: 'rgba(255,255,255,0.25)', borderRadius: 10, padding: '1px 7px', fontSize: 11, fontWeight: 700 }}>
              +{runQueue.length}
            </span>
          )}
        </button>
        {runQueue.length > 0 && !running && null}
        {runQueue.length > 0 && (
          <button onClick={() => setRunQueue([])}
            style={{ background: 'transparent', border: '1px solid var(--c-border)', color: 'var(--c-text4)', padding: '7px 10px', borderRadius: 8, fontSize: 12, cursor: 'pointer', fontFamily: 'inherit', flexShrink: 0 }}>
            Clear queue ({runQueue.length})
          </button>
        )}
      </div>

      {/* ── Left config panel ────────────────────────────────────────────────── */}
      <div style={{
        position: 'absolute', top: 56, left: 0, bottom: 20, width: 300,
        background: 'var(--c-sidebar)',
        borderRight: '1px solid var(--c-border)',
        borderBottom: '1px solid var(--c-border)',
        borderRadius: '0 0 12px 0',
        overflow: 'hidden', zIndex: 40, display: 'flex', flexDirection: 'column',
      }}>
        {/* Selected stage header */}
        {ALL_STAGES.filter(s => s.id === selectedStageId).map(stage => {
          const enabled = stageEnabled[stage.id]
          return (
            <div key={stage.id} style={{
              padding: '14px 16px 12px',
              borderBottom: '1px solid var(--c-border-inner)',
              background: 'var(--c-sticky-sidebar)',
              flexShrink: 0,
              display: 'flex', alignItems: 'center', gap: 10,
            }}>
              <div style={{ width: 9, height: 9, borderRadius: '50%', background: stage.color, flexShrink: 0 }} />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 14, fontWeight: 700, color: 'var(--c-text1)', lineHeight: 1.2 }}>{stage.label}</div>
                <div style={{ fontSize: 11, color: 'var(--c-text5)', marginTop: 1, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{stage.subtitle}</div>
              </div>
              <button onClick={() => scrollToStage(stage.id)} title="Jump to this stage on the canvas" style={{
                padding: '3px 8px', borderRadius: 7, flexShrink: 0,
                border: '1px solid var(--c-border-inner)',
                fontSize: 11, fontWeight: 500, cursor: 'pointer',
                background: 'transparent', color: 'var(--c-text4)', fontFamily: 'inherit',
              }}>→</button>
              {(!stage.always || stage.defaultOn) && (
                <button onClick={() => toggleStage(stage.id)} style={{
                  padding: '3px 10px', borderRadius: 7, flexShrink: 0,
                  border: `1px solid ${enabled ? 'var(--c-on-border)' : 'var(--c-border-inner)'}`,
                  fontSize: 11, fontWeight: 600, cursor: 'pointer',
                  background: enabled ? 'var(--c-on-bg)' : 'transparent',
                  color: enabled ? 'var(--c-on-text)' : 'var(--c-off-text)', fontFamily: 'inherit',
                }}>{enabled ? 'On' : 'Off'}</button>
              )}
            </div>
          )
        })}

        {/* Fields for the selected stage — scrollable fill */}
        <div style={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
        {ALL_STAGES.filter(s => s.id === selectedStageId).map(stage => {
          const enabled = stageEnabled[stage.id]
          return (
            <div key={stage.id} style={{ padding: '14px 16px 32px', display: 'flex', flexDirection: 'column', gap: 18 }}>
              {!enabled && (
                <div style={{ fontSize: 12, color: 'var(--c-text5)', padding: '8px 12px', background: 'var(--c-iter-bg)', borderRadius: 8, border: '1px solid var(--c-border-inner)' }}>
                  Stage is off — toggle On to include it in the pipeline.
                </div>
              )}

              {/* Fields */}
              {(() => {
                const normalFields   = stage.fields.filter(f => !f.advanced)
                const advFields      = stage.fields.filter(f =>  f.advanced)
                const advOpen        = advancedOpen[stage.id] || false
                const toggleAdv      = () => setAdvancedOpen(o => ({ ...o, [stage.id]: !o[stage.id] }))
                const renderField    = field => {
                const val = formValues[field.id]

                if (field.type === 'textarea') return (
                  <div key={field.id}>
                    <div style={S.label}>
                      {field.label}
                      {field.optional && <span style={{ color: 'var(--c-text6)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}> optional</span>}
                    </div>
                    {field.hint && <div style={S.hint}>{field.hint}</div>}
                    <textarea value={val || ''} onChange={e => setField(field.id, e.target.value)}
                      placeholder={field.placeholder || ''} rows={field.rows || 3}
                      style={{ ...S.input, resize: 'vertical' }} />
                  </div>
                )

                if (field.type === 'multi-image') return (
                  <MultiImageDropField key={field.id} field={field}
                    value={formValues[field.id] || []}
                    onChange={items => setField(field.id, items)}
                    onAddFile={file => uploadRefFile(file, stage.id)} />
                )

                if (field.type === 'image') return (
                  <ImageDropField key={field.id} field={field}
                    value={uploads[`${stage.id}_${field.slot}`]}
                    onChange={f => uploadFile(f, stage.id, field.slot)} />
                )

                if (field.type === 'audio') return (
                  <AudioDropField key={field.id} field={field}
                    value={uploads[`${stage.id}_${field.slot}`]}
                    onChange={f => uploadFile(f, stage.id, field.slot)} />
                )

                if (field.type === 'text') return (
                  <div key={field.id}>
                    <div style={S.label}>
                      {field.label}
                      {field.optional && <span style={{ color: 'var(--c-text6)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}> optional</span>}
                    </div>
                    {field.hint && <div style={S.hint}>{field.hint}</div>}
                    <input type="text" value={val || ''} onChange={e => setField(field.id, e.target.value)}
                      placeholder={field.placeholder || ''} style={S.input} />
                  </div>
                )

                if (field.type === 'slider') return (
                  <SliderField key={field.id} field={field} value={val}
                    onChange={v => setField(field.id, v)} />
                )

                if (field.type === 'select') return (
                  <div key={field.id}>
                    <div style={S.label}>
                      {field.label}
                      {field.optional && <span style={{ color: 'var(--c-text6)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}> optional</span>}
                    </div>
                    {field.hint && <div style={S.hint}>{field.hint}</div>}
                    <select value={val !== undefined ? val : (field.default || '')}
                      onChange={e => setField(field.id, e.target.value)} style={S.select}>
                      {field.options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                    </select>
                  </div>
                )

                if (field.type === 'model-select') return (
                  <ModelSelectField key={field.id} field={field}
                    value={val || (modelsData.checkpoints || [])[0]}
                    options={modelsData.checkpoints || []} known={KNOWN_MODELS}
                    onChange={v => setField(field.id, v)} />
                )

                if (field.type === 'upscaler-select') return (
                  <ModelSelectField key={field.id} field={field}
                    value={val || (modelsData.upscalers || [])[0]}
                    options={modelsData.upscalers || []} known={KNOWN_UPSCALERS}
                    onChange={v => setField(field.id, v)} />
                )

                if (field.type === 'lora-select') return (
                  <div key={field.id}>
                    <div style={S.label}>
                      {field.label}
                      {field.optional && <span style={{ color: 'var(--c-text6)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}> optional</span>}
                    </div>
                    {field.hint && <div style={S.hint}>{field.hint}</div>}
                    <select value={val || ''} onChange={e => setField(field.id, e.target.value)} style={S.select}>
                      <option value=''>— None —</option>
                      {(modelsData.loras || []).map(m => <option key={m} value={m}>{m}</option>)}
                    </select>
                  </div>
                )

                return null
                } // end renderField
                return (
                  <>
                    {normalFields.map(renderField)}
                    {advFields.length > 0 && (
                      <div style={{ marginTop: 4 }}>
                        <button onClick={toggleAdv} style={{
                          display: 'flex', alignItems: 'center', gap: 6, width: '100%',
                          padding: '7px 10px', background: 'rgba(255,255,255,0.03)',
                          border: '1px solid var(--c-border-inner)', borderRadius: 8,
                          cursor: 'pointer', color: 'var(--c-text5)', fontSize: 12,
                          fontFamily: 'inherit', fontWeight: 500,
                        }}>
                          <span style={{ fontSize: 9, transition: 'transform 0.2s', transform: advOpen ? 'rotate(90deg)' : 'none', display: 'inline-block' }}>▶</span>
                          Advanced
                        </button>
                        {advOpen && (
                          <div style={{ marginTop: 12, display: 'flex', flexDirection: 'column', gap: 18 }}>
                            {advFields.map(renderField)}
                          </div>
                        )}
                      </div>
                    )}
                  </>
                )
              })()}
            </div>
          )
        })}
        </div>{/* end scrollable fill */}
      </div>

      {/* ── Main content area ── */}
      <div className="main-scroll" style={{
        position: 'absolute', top: 56, left: 300, right: showHistory ? 420 : 0, bottom: 20,
        transition: 'right 0.3s cubic-bezier(0.4,0,0.2,1)',
        overflowX: 'auto', overflowY: 'hidden',
        background: 'var(--c-main)', padding: '20px 24px 40px',
        display: 'flex', flexDirection: 'column',
      }}>
        {/* Pipeline flow bar */}
        <div style={{
          display: 'flex', alignItems: 'center', gap: 0,
          overflowX: 'auto', marginBottom: 16, paddingBottom: 2,
          scrollbarWidth: 'none', flexShrink: 0,
        }}>
          {ALL_STAGES.map((stage, i) => {
            const enabled = stageEnabled[stage.id]
            const st = stageStatuses[stage.id]
            return (
              <React.Fragment key={stage.id}>
                <button
                  onClick={() => setSelectedStageId(stage.id)}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 5,
                    padding: '5px 11px', borderRadius: 20, flexShrink: 0,
                    border: `1px solid ${selectedStageId === stage.id ? stage.color : enabled ? 'var(--c-border-card)' : 'var(--c-flow-disabled)'}`,
                    background: selectedStageId === stage.id ? `${stage.color}20` : 'transparent',
                    cursor: 'pointer', fontFamily: 'inherit',
                    opacity: enabled ? 1 : 0.35,
                    transition: 'all 0.15s',
                  }}
                >
                  <div style={{
                    width: 6, height: 6, borderRadius: '50%', flexShrink: 0,
                    background: st === 'done' ? '#22c55e' : st === 'running' ? stage.color : st === 'error' ? '#f87171' : enabled ? stage.color : 'var(--c-text6)',
                    animation: st === 'running' ? 'pulse 1.2s ease-in-out infinite' : 'none',
                  }} />
                  <span style={{
                    fontSize: 12, fontWeight: selectedStageId === stage.id ? 600 : 500,
                    color: selectedStageId === stage.id ? stage.color : enabled ? 'var(--c-flow-text-enabled)' : 'var(--c-text6)',
                  }}>{stage.label}</span>
                </button>
                {i < ALL_STAGES.length - 1 && (
                  <span style={{ color: 'var(--c-flow-divider)', fontSize: 12, padding: '0 2px', flexShrink: 0, userSelect: 'none' }}>›</span>
                )}
              </React.Fragment>
            )
          })}
        </div>

        {/* Stage cards — horizontal scroll row */}
        <div ref={cardsRowRef} style={{ display: 'flex', flexDirection: 'row', gap: 16, flex: 1, overflowX: 'auto', paddingBottom: 8, alignItems: 'flex-start' }}>
          {ALL_STAGES.map((stage, idx) => {
            const enabled = stageEnabled[stage.id]
            const st = stageStatuses[stage.id]
            const output = stageOutputs[stage.id]
            const error = stageErrors[stage.id]
            const isFinal = stage.id === lastActive?.id
            const isSelected = stage.id === selectedStageId

            return (
              <div key={stage.id} ref={el => { stageCardRefs.current[stage.id] = el }} className="pipeline-card" style={{
                background: 'var(--c-card)',
                border: `1.5px solid ${isSelected ? stage.color + '60' : st === 'running' ? stage.color + '40' : 'var(--c-border-card)'}`,
                borderRadius: 14,
                boxShadow: isSelected ? `0 0 0 3px ${stage.color}20, 0 4px 20px rgba(0,0,0,0.4)` : '0 2px 8px rgba(0,0,0,0.3)',
                overflow: 'hidden',
                opacity: enabled ? 1 : 0.45,
                transition: 'border 0.2s, box-shadow 0.2s',
                flexShrink: 0, width: 360,
              }}>
                {/* Color accent stripe */}
                <div style={{
                  height: 3,
                  background: enabled ? `linear-gradient(90deg, ${stage.color}, ${stage.color}00)` : 'rgba(0,0,0,0.05)',
                }} />

                {/* Card header */}
                <div style={{
                  padding: '12px 14px 10px',
                  borderBottom: enabled ? '1px solid var(--c-border-inner)' : 'none',
                  display: 'flex', alignItems: 'center', gap: 10,
                  background: isSelected ? `${stage.color}10` : 'transparent',
                }}>
                  <div style={{
                    width: 8, height: 8, borderRadius: '50%', flexShrink: 0,
                    background: st === 'done' ? '#22c55e' : st === 'running' ? stage.color : st === 'error' ? '#f87171' : st === 'queued' ? '#f59e0b' : enabled ? stage.color + '60' : 'rgba(0,0,0,0.15)',
                    boxShadow: st === 'running' ? `0 0 6px ${stage.color}` : 'none',
                    animation: st === 'running' ? 'pulse 1.2s ease-in-out infinite' : 'none',
                  }} />
                  <div style={{ flex: 1, minWidth: 0, cursor: 'pointer' }}
                    onClick={() => { setSelectedStageId(stage.id); focusStage(idx) }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <span style={{ fontSize: 14, fontWeight: 700, color: enabled ? 'var(--c-text1)' : 'var(--c-text6)', letterSpacing: '-0.01em' }}>{stage.label}</span>
                      {st === 'running' && <span style={{ fontSize: 11, color: stage.color }}>Processing…</span>}
                      {st === 'done' && stageLocked[stage.id] && output
                        ? <span style={{ fontSize: 10, color: '#60a5fa', background: 'rgba(96,165,250,0.12)', padding: '1px 7px', borderRadius: 8, border: '1px solid rgba(96,165,250,0.25)' }}>Frozen</span>
                        : st === 'done' && <span style={{ fontSize: 11, color: '#22c55e' }}>✓ Done</span>}
                      {st === 'error' && <span style={{ fontSize: 11, color: '#f87171' }}>Error</span>}
                      {st === 'queued' && <span style={{ fontSize: 11, color: '#f59e0b' }}>Queued</span>}
                      {isFinal && enabled && !st && (
                        <span style={{ fontSize: 10, color: stage.color, background: `${stage.color}18`, padding: '1px 7px', borderRadius: 8, border: `1px solid ${stage.color}30` }}>Final</span>
                      )}
                    </div>
                    <div style={{ fontSize: 11, color: 'var(--c-text5)', marginTop: 2 }}>{stage.subtitle}</div>
                  </div>
                  <div style={{ display: 'flex', gap: 5, flexShrink: 0, alignItems: 'center' }}>
                    {enabled && output && !running && (
                      <button onClick={() => toggleLock(stage.id)} title={stageLocked[stage.id] ? 'Unfreeze' : 'Freeze'}
                        style={{
                          padding: '3px 8px', borderRadius: 6,
                          border: `1px solid ${stageLocked[stage.id] ? 'rgba(96,165,250,0.4)' : 'var(--c-border-card)'}`,
                          fontSize: 10, fontWeight: 600, cursor: 'pointer',
                          background: stageLocked[stage.id] ? 'rgba(96,165,250,0.12)' : 'transparent',
                          color: stageLocked[stage.id] ? '#60a5fa' : 'var(--c-text5)', fontFamily: 'inherit',
                        }}>
                        {stageLocked[stage.id] ? '● Frozen' : 'Freeze'}
                      </button>
                    )}
                    {enabled && idx > 0 && stageOutputs[ALL_STAGES[idx - 1]?.id] && !running && (
                      <button onClick={() => runPipeline({}, stage.id)}
                        style={{
                          padding: '3px 8px', borderRadius: 6,
                          border: `1px solid ${stage.color}50`,
                          fontSize: 10, fontWeight: 600, cursor: 'pointer',
                          background: `${stage.color}18`, color: stage.color, fontFamily: 'inherit',
                        }}>▶ from here</button>
                    )}
                    {(!stage.always || stage.defaultOn) && (
                      <button onClick={() => toggleStage(stage.id)} style={{
                        padding: '4px 10px', borderRadius: 7,
                        border: `1px solid ${enabled ? 'var(--c-on-border)' : 'var(--c-border-inner)'}`,
                        fontSize: 11, fontWeight: 600, cursor: 'pointer',
                        background: enabled ? 'var(--c-on-bg)' : 'transparent',
                        color: enabled ? 'var(--c-on-text)' : 'var(--c-off-text)', fontFamily: 'inherit',
                      }}>
                        {enabled ? 'On' : 'Off'}
                      </button>
                    )}
                  </div>
                </div>

                {/* Card body — fields (inline editing) */}
                {enabled && (
                  <div style={{ padding: '14px 14px 4px', display: 'flex', flexDirection: 'column', gap: 16 }}>

                    {stage.fields.map(field => {
                      const val = formValues[field.id]

                      if (field.type === 'textarea') return (
                        <div key={field.id}>
                          <div style={S.label}>
                            {field.label}
                            {field.optional && <span style={{ color: 'var(--c-text6)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}> optional</span>}
                          </div>
                          {field.hint && <div style={S.hint}>{field.hint}</div>}
                          <textarea value={val || ''} onChange={e => setField(field.id, e.target.value)}
                            placeholder={field.placeholder || ''} rows={field.rows || 3}
                            style={{ ...S.input, resize: 'vertical' }} />
                        </div>
                      )
                      if (field.type === 'text') return (
                        <div key={field.id}>
                          <div style={S.label}>
                            {field.label}
                            {field.optional && <span style={{ color: 'var(--c-text6)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}> optional</span>}
                          </div>
                          {field.hint && <div style={S.hint}>{field.hint}</div>}
                          <input type="text" value={val || ''} onChange={e => setField(field.id, e.target.value)}
                            placeholder={field.placeholder || ''} style={S.input} />
                        </div>
                      )
                      if (field.type === 'image') return (
                        <ImageDropField key={field.id} field={field}
                          value={uploads[`${stage.id}_${field.slot}`]}
                          onChange={f => uploadFile(f, stage.id, field.slot)} />
                      )
                      if (field.type === 'audio') return (
                        <AudioDropField key={field.id} field={field}
                          value={uploads[`${stage.id}_${field.slot}`]}
                          onChange={f => uploadFile(f, stage.id, field.slot)} />
                      )
                      if (field.type === 'slider') return (
                        <SliderField key={field.id} field={field} value={val}
                          onChange={v => setField(field.id, v)} />
                      )
                      if (field.type === 'select') return (
                        <div key={field.id}>
                          <div style={S.label}>
                            {field.label}
                            {field.optional && <span style={{ color: 'var(--c-text6)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}> optional</span>}
                          </div>
                          {field.hint && <div style={S.hint}>{field.hint}</div>}
                          <select value={val !== undefined ? val : (field.default || '')}
                            onChange={e => setField(field.id, e.target.value)} style={S.select}>
                            {field.options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                          </select>
                        </div>
                      )
                      if (field.type === 'model-select') return (
                        <ModelSelectField key={field.id} field={field}
                          value={val || (modelsData.checkpoints || [])[0]}
                          options={modelsData.checkpoints || []} known={KNOWN_MODELS}
                          onChange={v => setField(field.id, v)} />
                      )
                      if (field.type === 'upscaler-select') return (
                        <ModelSelectField key={field.id} field={field}
                          value={val || (modelsData.upscalers || [])[0]}
                          options={modelsData.upscalers || []} known={KNOWN_UPSCALERS}
                          onChange={v => setField(field.id, v)} />
                      )
                      if (field.type === 'lora-select') return (
                        <div key={field.id}>
                          <div style={S.label}>
                            {field.label}
                            {field.optional && <span style={{ color: 'var(--c-text6)', fontWeight: 400, fontSize: 10, textTransform: 'none', letterSpacing: 0 }}> optional</span>}
                          </div>
                          {field.hint && <div style={S.hint}>{field.hint}</div>}
                          <select value={val || ''} onChange={e => setField(field.id, e.target.value)} style={S.select}>
                            <option value=''>— None —</option>
                            {(modelsData.loras || []).map(m => <option key={m} value={m}>{m}</option>)}
                          </select>
                        </div>
                      )
                      if (field.type === 'multi-image') return (
                        <MultiImageDropField key={field.id} field={field}
                          value={formValues[field.id] || []}
                          onChange={items => setField(field.id, items)}
                          onAddFile={file => uploadRefFile(file, stage.id)} />
                      )
                      return null
                    })}

                    {/* Prompt Preview — concept stage only */}
                    {stage.id === 'concept' && (
                      <div style={{ borderTop: '1px solid var(--c-border-inner)', paddingTop: 14, marginTop: 2 }}>
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: promptPreview ? 10 : 0 }}>
                          <div style={{ fontSize: 10, fontWeight: 700, color: 'var(--c-text5)', letterSpacing: '0.06em', textTransform: 'uppercase' }}>Prompt Preview</div>
                          <button onClick={fetchPromptPreview} disabled={promptPreviewLoading}
                            style={{
                              padding: '3px 10px', borderRadius: 6, fontSize: 11, fontWeight: 600, cursor: 'pointer', fontFamily: 'inherit',
                              background: 'transparent', border: '1px solid var(--c-border-card)',
                              color: 'var(--c-text4)',
                            }}>
                            {promptPreviewLoading ? 'Building…' : promptPreview ? '↺ Refresh' : 'Preview what gets sent →'}
                          </button>
                        </div>
                        {promptPreview && !promptPreview.error && (
                          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 10 }}>
                            {promptPreview.matched_style && (
                              <div style={{ padding: '7px 10px', borderRadius: 7, background: 'rgba(96,165,250,0.08)', border: '1px solid rgba(96,165,250,0.2)', fontSize: 11, color: '#93c5fd', lineHeight: 1.5 }}>
                                <span style={{ fontWeight: 700 }}>Style translated:</span> "{promptPreview.matched_style}" → neutral aesthetic descriptors so your character isn't replaced
                              </div>
                            )}
                            <div>
                              <div style={{ fontSize: 10, fontWeight: 700, color: '#22c55e', letterSpacing: '0.05em', textTransform: 'uppercase', marginBottom: 4 }}>Positive prompt</div>
                              <div style={{ fontSize: 11, color: 'var(--c-text3)', lineHeight: 1.6, background: 'var(--c-log-bg)', borderRadius: 7, padding: '8px 10px', wordBreak: 'break-word', fontFamily: 'monospace' }}>{promptPreview.positive}</div>
                            </div>
                            <div>
                              <div style={{ fontSize: 10, fontWeight: 700, color: '#f87171', letterSpacing: '0.05em', textTransform: 'uppercase', marginBottom: 4 }}>Negative prompt</div>
                              <div style={{ fontSize: 11, color: 'var(--c-text4)', lineHeight: 1.6, background: 'var(--c-log-bg)', borderRadius: 7, padding: '8px 10px', wordBreak: 'break-word', fontFamily: 'monospace' }}>{promptPreview.negative}</div>
                            </div>
                          </div>
                        )}
                        {promptPreview?.error && (
                          <div style={{ fontSize: 11, color: '#fca5a5', marginTop: 8 }}>{promptPreview.error}</div>
                        )}
                      </div>
                    )}
                  </div>
                )}

                {/* Stage output */}
                {enabled && output && (
                  <div style={{ padding: '10px 14px 14px' }}>
                    <div style={{ fontSize: 10, color: isFinal ? '#22c55e' : 'var(--c-text4)', fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', marginBottom: 8 }}>
                      {isFinal ? 'Final Output' : `${stage.label} Output`}
                    </div>
                    <OutputPreview output={output} isFinal={isFinal} />
                    {output.seed != null && ['concept','render','refine','sequence'].includes(stage.id) && (
                      <div style={{ marginTop: 8, padding: '6px 10px', borderRadius: 7, background: 'rgba(255,255,255,0.03)', border: '1px solid var(--c-border-inner)', fontSize: 11, display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span style={{ color: 'var(--c-text5)' }}>Seed <strong style={{ color: 'var(--c-text3)', fontVariantNumeric: 'tabular-nums' }}>{output.seed}</strong></span>
                        <button onClick={() => setField(`${stage.id}_seed`, String(output.seed))}
                          style={{ marginLeft: 'auto', fontSize: 11, padding: '3px 9px', borderRadius: 6, cursor: 'pointer', whiteSpace: 'nowrap',
                            background: formValues[`${stage.id}_seed`] === String(output.seed) ? 'rgba(52,211,153,0.15)' : 'var(--c-iter-btn)',
                            color: formValues[`${stage.id}_seed`] === String(output.seed) ? '#34d399' : 'var(--c-text3)',
                            border: '1px solid var(--c-border-inner)' }}>
                          {formValues[`${stage.id}_seed`] === String(output.seed) ? '🔒 Locked' : 'Lock this seed'}
                        </button>
                      </div>
                    )}
                    {stage.id === 'concept' && (() => {
                      const latestEval = [...iterations].reverse().find(it => it.evalReport)?.evalReport
                      if (!latestEval) return null
                      const scoreColor = latestEval.score == null ? 'var(--c-text5)' : latestEval.score >= 0.8 ? '#22c55e' : latestEval.score >= 0.5 ? '#f59e0b' : '#f87171'
                      const patch  = latestEval.patch
                      const failed = patch?.failed_checks || []
                      const canRetry = failed.length > 0
                      return (
                        <div style={{ marginTop: 8, padding: '7px 10px', borderRadius: 7, background: 'rgba(255,255,255,0.03)', border: '1px solid var(--c-border-inner)', fontSize: 11, display: 'flex', flexDirection: 'column', gap: 6 }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                            <span style={{ color: 'var(--c-text5)', flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontStyle: 'italic' }}>"{latestEval.caption}"</span>
                            <span style={{ fontWeight: 700, color: scoreColor, flexShrink: 0 }}>{latestEval.score != null ? `${Math.round(latestEval.score * 100)}% match` : 'Caption only'}</span>
                          </div>
                          {canRetry && (
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                              <span style={{ color: '#f59e0b', flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={`Off-target: ${failed.join(', ')}`}>⚠ {failed.join(' · ')}</span>
                              <button onClick={() => retryConceptWithEval(patch)} disabled={running}
                                title="Re-run the concept (and forward) with stronger emphasis on the elements the evaluator says are off-target."
                                style={{ flexShrink: 0, fontSize: 11, padding: '3px 9px', borderRadius: 6, cursor: running ? 'default' : 'pointer', whiteSpace: 'nowrap',
                                  opacity: running ? 0.5 : 1, background: 'rgba(245,158,11,0.15)', color: '#f59e0b', border: '1px solid rgba(245,158,11,0.3)' }}>
                                Retry with fixes
                              </button>
                            </div>
                          )}
                        </div>
                      )
                    })()}
                  </div>
                )}

                {/* Sequence: no real video model warning */}
                {enabled && stage.id === 'sequence' && setupData?.video_caps && !setupData.video_caps.animatediff && !setupData.video_caps.wan21 && (
                  <div style={{ padding: '0 14px 12px' }}>
                    <div style={{ fontSize: 11, color: '#fb923c', padding: '8px 12px', background: 'rgba(251,146,60,0.08)', borderRadius: 7, border: '1px solid rgba(251,146,60,0.2)', lineHeight: 1.6 }}>
                      <strong>No video model installed</strong> — sequence will output still frames with no motion.<br/>
                      <span style={{ color: 'var(--c-text5)' }}>Install <strong>AnimateDiff + an SD 1.5 checkpoint</strong> or <strong>Wan2.1 I2V models</strong> in Setup for real video.</span>
                    </div>
                  </div>
                )}

                {/* Soft-dep pre-run warning (e.g. audiocraft not installed) */}
                {enabled && !error && !running && (() => {
                  const sd = setupData?.soft_deps?.[stage.id]
                  if (!sd) return null
                  const missing = Object.entries(sd).filter(([, ok]) => !ok).map(([name]) => name)
                  if (!missing.length) return null
                  const cmds = { audiocraft: 'pip install audiocraft', torch: 'pip install torch' }
                  return (
                    <div style={{ padding: '0 14px 12px' }}>
                      <div style={{ fontSize: 11, color: '#fbbf24', padding: '8px 12px', background: 'rgba(245,158,11,0.08)', borderRadius: 7, border: '1px solid rgba(245,158,11,0.2)', lineHeight: 1.6 }}>
                        <strong>Missing:</strong> {missing.join(', ')} — this stage will be skipped.<br/>
                        {missing.map(p => cmds[p] && <span key={p} style={{ fontFamily: 'monospace', fontSize: 10, background: 'rgba(0,0,0,0.2)', padding: '1px 5px', borderRadius: 4, marginRight: 6 }}>{cmds[p]}</span>)}
                      </div>
                    </div>
                  )
                })()}

                {/* Stage error */}
                {enabled && error && (
                  <div style={{ padding: '10px 14px 14px', position: 'relative' }}>
                    <div style={{
                      fontSize: 12, color: '#fca5a5', padding: '10px 36px 10px 12px',
                      wordBreak: 'break-word', whiteSpace: 'pre-wrap',
                      background: 'rgba(239,68,68,0.1)', borderRadius: 8,
                      border: '1px solid rgba(239,68,68,0.2)', lineHeight: 1.55,
                    }}>{error}</div>
                    <button onClick={() => navigator.clipboard.writeText(error)}
                      style={{ position: 'absolute', top: 16, right: 20, background: 'none', border: 'none', cursor: 'pointer', color: 'var(--c-text5)', fontSize: 13 }}>⎘</button>
                  </div>
                )}

                {enabled && <div style={{ height: 8 }} />}
              </div>
            )
          })}
        </div>
      </div>

      {/* ── History panel ─────────────────────────────────────────────────── */}
      <div style={{
        position: 'absolute', top: 56, right: 0, bottom: 20, width: 420,
        background: 'var(--c-sidebar)',
        borderLeft: '1px solid var(--c-border)',
        borderBottom: '1px solid var(--c-border)',
        borderRadius: '0 0 0 12px',
        display: 'flex', flexDirection: 'column',
        transform: showHistory ? 'translateX(0)' : 'translateX(100%)',
        transition: 'transform 0.3s cubic-bezier(0.4,0,0.2,1)',
        zIndex: 30, overflow: 'hidden',
      }}>
        {/* Panel header */}
        <div style={{
          padding: '14px 16px 12px',
          background: 'var(--c-sticky-sidebar)',
          borderBottom: '1px solid var(--c-border-inner)',
          display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexShrink: 0,
        }}>
          <div>
            <div style={{ fontSize: 14, fontWeight: 700, color: 'var(--c-text1)' }}>Iteration History</div>
            <div style={{ fontSize: 11, color: 'var(--c-text5)', marginTop: 1 }}>{iterations.length} {iterations.length === 1 ? 'run' : 'runs'}</div>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            {iterations.length > 0 && (
              <button onClick={() => { setIterations([]); setCompareItem(null) }}
                style={{ background: 'var(--c-glass)', border: '1px solid var(--c-border)', cursor: 'pointer', color: 'var(--c-text4)', fontSize: 11, fontFamily: 'inherit', fontWeight: 500, padding: '0 10px', height: 28, borderRadius: 7 }}
                onMouseEnter={e => { e.target.style.background = 'var(--c-border)'; e.target.style.color = 'var(--c-text2)' }}
                onMouseLeave={e => { e.target.style.background = 'var(--c-glass)'; e.target.style.color = 'var(--c-text4)' }}>Clear</button>
            )}
            <button onClick={() => setShowHistory(false)}
              style={{ background: 'var(--c-glass)', border: '1px solid var(--c-border)', cursor: 'pointer', color: 'var(--c-text4)', width: 28, height: 28, borderRadius: 7, fontSize: 16, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>×</button>
          </div>
        </div>

        {/* Panel content — outer div is the scroll container, inner div carries the layout */}
        <div style={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
        <div style={{ padding: 20, display: 'flex', flexDirection: 'column', gap: 20 }}>
          {iterations.length === 0 ? (
            <div style={{ textAlign: 'center', color: 'var(--c-text6)', fontSize: 13, marginTop: 40 }}>
              Run the pipeline to see outputs here.
            </div>
          ) : (() => {
            // All pipeline stages — shown in the filmstrip if they produced any output
            const FILM_STAGES = ALL_STAGES.map(s => s.id)
            const FILM_LABELS = ALL_STAGES.reduce((a, s) => ({ ...a, [s.id]: s.label }), {})

            const latest = iterations[iterations.length - 1]

            // Resolve what to show in the compare area for a given iter+stage selection
            const resolveOutput = (iter, stageId) => {
              if (!stageId) return iter.output
              return iter.snapshot?.[stageId] || iter.output
            }

            const beforeOutput = compareItem ? resolveOutput(iterations[compareItem.iterIdx], compareItem.stageId) : null
            const afterStageId  = compareItem?.stageId || null
            const afterOutput   = afterStageId ? resolveOutput(latest, afterStageId) : latest.output

            return (
              <>
                {/* ── Compare area ── */}
                {compareItem ? (
                  <div>
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, marginBottom: 8 }}>
                      <div>
                        <div style={{ fontSize: 10, color: 'var(--c-text5)', fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', marginBottom: 6, textAlign: 'center' }}>
                          {iterations[compareItem.iterIdx].label}{compareItem.stageId ? ` · ${FILM_LABELS[compareItem.stageId] || compareItem.stageId}` : ''}
                        </div>
                        <OutputPreview output={beforeOutput} />
                      </div>
                      <div>
                        <div style={{ fontSize: 10, color: '#22c55e', fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', marginBottom: 6, textAlign: 'center' }}>
                          Latest{afterStageId ? ` · ${FILM_LABELS[afterStageId] || afterStageId}` : ''}
                        </div>
                        <OutputPreview output={afterOutput} isFinal />
                      </div>
                    </div>
                    <button onClick={() => setCompareItem(null)}
                      style={{ fontSize: 12, color: 'var(--c-text5)', background: 'none', border: 'none', cursor: 'pointer', fontFamily: 'inherit' }}>
                      ← Latest only
                    </button>
                  </div>
                ) : (
                  <OutputPreview output={latest.output} isFinal />
                )}

                {/* ── Run history cards ── */}
                {iterations.length > 0 && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <div style={{ fontSize: 10, color: 'var(--c-text5)', fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase' }}>All Runs</div>
                    {[...iterations].reverse().map((iter, revIdx) => {
                      const idx      = iterations.length - 1 - revIdx
                      const isLatest = idx === iterations.length - 1
                      const isSelected = compareItem?.iterIdx === idx
                      const snapStages = FILM_STAGES.filter(sid => {
                        const o = iter.snapshot?.[sid]
                        return o && (o.url || o.type === 'storyboard' || o.type === 'script')
                      })

                      return (
                        <div key={iter.id} style={{
                          border: `1.5px solid ${isLatest ? 'rgba(34,197,94,0.35)' : isSelected ? '#60a5fa' : 'var(--c-border-card)'}`,
                          borderRadius: 10, overflow: 'hidden', background: 'var(--c-glass)',
                        }}>
                          {/* Card header */}
                          <div style={{ padding: '8px 12px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', borderBottom: '1px solid var(--c-border-inner)' }}>
                            <span style={{ fontSize: 12, fontWeight: 600, color: isLatest ? '#22c55e' : 'var(--c-text2)' }}>
                              {isLatest ? '● ' : ''}{iter.label}
                            </span>
                            <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                              {!isLatest && iter.snapshot && Object.keys(iter.snapshot).length > 0 && (
                                <button onClick={() => { restoreIteration(iter); setShowHistory(false) }}
                                  style={{ fontSize: 10, fontWeight: 600, color: '#60a5fa', background: 'none', border: '1px solid rgba(96,165,250,0.3)', borderRadius: 5, padding: '2px 7px', cursor: 'pointer', fontFamily: 'inherit' }}>
                                  Restore
                                </button>
                              )}
                            </div>
                          </div>

                          {/* Stage filmstrip */}
                          {snapStages.length > 0 && (
                            <div style={{ padding: '8px 10px 4px', display: 'flex', gap: 6, overflowX: 'auto' }}>
                              {snapStages.map(sid => {
                                const out = iter.snapshot[sid]
                                const isStageSel = isSelected && compareItem?.stageId === sid
                                const isHov = hoveredThumb?.iterIdx === idx && hoveredThumb?.stageId === sid
                                return (
                                  <div key={sid}
                                    onMouseEnter={() => !isLatest && setHoveredThumb({ iterIdx: idx, stageId: sid })}
                                    onMouseLeave={() => setHoveredThumb(null)}
                                    style={{ flexShrink: 0, textAlign: 'center' }}>
                                    {/* Thumbnail */}
                                    <div style={{ position: 'relative', width: 80, height: 62, borderRadius: 6, overflow: 'hidden',
                                      border: `2px solid ${isStageSel ? '#60a5fa' : isHov ? 'rgba(255,255,255,0.2)' : 'var(--c-border-card)'}`,
                                      transition: 'border-color 0.1s', cursor: isLatest ? 'default' : 'pointer',
                                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                                      background: out.type === 'audio' ? 'rgba(232,121,249,0.12)' : out.type === 'storyboard' || out.type === 'script' ? 'rgba(167,139,250,0.12)' : out.type === 'video' ? 'rgba(0,0,0,0.5)' : 'transparent',
                                    }}
                                      onClick={() => !isLatest && setCompareItem(isStageSel ? null : { iterIdx: idx, stageId: sid })}
                                    >
                                      {(out.type === 'image' || (out.type === 'layout' && out.url)) && (
                                        <img src={out.url} alt={sid} style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
                                      )}
                                      {out.type === 'video' && out.url && (
                                        <video src={out.url} muted style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
                                      )}
                                      {out.type === 'audio' && (
                                        <span style={{ fontSize: 22 }}>♪</span>
                                      )}
                                      {(out.type === 'storyboard' || out.type === 'script') && (
                                        <div style={{ fontSize: 9, color: '#c4b5fd', padding: '4px 5px', lineHeight: 1.4, overflow: 'hidden', maxHeight: '100%', display: '-webkit-box', WebkitLineClamp: 4, WebkitBoxOrient: 'vertical', textOverflow: 'ellipsis' }}>
                                          {out.narrative_context?.character || out.narrative_context?.scene || out.story || 'Story Brief'}
                                        </div>
                                      )}
                                      {isStageSel && (
                                        <div style={{ position: 'absolute', top: 4, right: 4, background: '#60a5fa',
                                          borderRadius: 3, padding: '1px 5px', fontSize: 9, fontWeight: 700, color: '#fff' }}>
                                          comparing
                                        </div>
                                      )}
                                    </div>

                                    {/* Stage label */}
                                    <div style={{ fontSize: 10, color: isStageSel ? '#60a5fa' : 'var(--c-text6)', marginTop: 3, fontWeight: isStageSel ? 700 : 400 }}>
                                      {FILM_LABELS[sid] || sid}
                                    </div>

                                    {/* Re-run button — shown on hover, below label, no layout shift in filmstrip */}
                                    {!isLatest && isHov && (
                                      <button onClick={() => pinAndRun(iter, sid)}
                                        style={{ marginTop: 3, width: '100%', fontSize: 9, fontWeight: 700, padding: '3px 0',
                                          borderRadius: 4, cursor: 'pointer', fontFamily: 'inherit', whiteSpace: 'nowrap',
                                          background: 'rgba(251,191,36,0.15)', color: '#fbbf24',
                                          border: '1px solid rgba(251,191,36,0.35)' }}>
                                        ▶ Re-run from here
                                      </button>
                                    )}
                                  </div>
                                )
                              })}
                            </div>
                          )}

                          {/* Final output thumbnail + compare action */}
                          <div style={{ padding: '6px 10px 10px', display: 'flex', gap: 8, alignItems: 'flex-start' }}>
                            {iter.output?.type === 'image' && (
                              <div onClick={() => isLatest ? null : setCompareItem(isSelected && !compareItem?.stageId ? null : { iterIdx: idx, stageId: null })}
                                style={{ flexShrink: 0, cursor: isLatest ? 'default' : 'pointer' }}>
                                <div style={{
                                  width: 64, height: 52, borderRadius: 6, overflow: 'hidden',
                                  border: `1.5px solid ${isSelected && !compareItem?.stageId ? '#60a5fa' : 'var(--c-border-card)'}`,
                                }}>
                                  <img src={iter.output.url} alt={iter.label} style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
                                </div>
                              </div>
                            )}
                            <div style={{ flex: 1, minWidth: 0 }}>
                              <div style={{ fontSize: 10, color: 'var(--c-text5)', lineHeight: 1.5 }}>
                                {snapStages.length > 0
                                  ? `${snapStages.length} stage${snapStages.length > 1 ? 's' : ''} — click any to compare`
                                  : 'Click thumbnail to compare'}
                              </div>
                              {isLatest && <div style={{ fontSize: 10, color: '#22c55e', marginTop: 2 }}>Current output</div>}
                            </div>
                          </div>

                          {/* ── EVAL BLOCK — evaluation report panel (removable) ─────────────── */}
                          {iter.evalReport && (() => {
                            const rep = iter.evalReport
                            const scoreColor = rep.score == null ? 'var(--c-text5)' : rep.score >= 0.8 ? '#22c55e' : rep.score >= 0.5 ? '#f59e0b' : '#f87171'
                            return (
                              <div style={{ marginTop: 8, padding: '8px 10px', borderRadius: 7, background: 'rgba(255,255,255,0.03)', border: '1px solid var(--c-border-inner)', fontSize: 10 }}>
                                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 5 }}>
                                  <span style={{ fontWeight: 700, color: 'var(--c-text4)', letterSpacing: '0.05em', textTransform: 'uppercase' }}>Eval</span>
                                  <span style={{ fontWeight: 700, color: scoreColor }}>{rep.score != null ? `${Math.round(rep.score * 100)}% match` : 'Caption only'}</span>
                                </div>
                                <div style={{ color: 'var(--c-text5)', lineHeight: 1.5, marginBottom: rep.checks.length ? 6 : 0, fontStyle: 'italic' }}>"{rep.caption}"</div>
                                {rep.checks.map((c, ci) => (
                                  <div key={ci} style={{ display: 'flex', alignItems: 'flex-start', gap: 5, marginTop: 3 }}>
                                    <span style={{ color: c.pass ? '#22c55e' : '#f87171', flexShrink: 0 }}>{c.pass ? '✓' : '✗'}</span>
                                    <span style={{ color: c.pass ? 'var(--c-text4)' : '#fca5a5' }}>{c.label}</span>
                                    {!c.pass && <span style={{ color: 'var(--c-text6)', marginLeft: 2 }}>— {c.answer}</span>}
                                  </div>
                                ))}
                                {rep.score < 0.8 && rep.patch && (
                                  <button
                                    onClick={() => {
                                      if (!buildPayloadRef.current || !executePayloadRef.current) return
                                      const payload = buildPayloadRef.current({}, null, null, null, rep.patch)
                                      if (running) setRunQueue(prev => [...prev, payload])
                                      else executePayloadRef.current(payload)
                                    }}
                                    style={{
                                      marginTop: 8, width: '100%', padding: '5px 0', borderRadius: 6,
                                      fontSize: 10, fontWeight: 700, fontFamily: 'inherit',
                                      background: 'rgba(245,158,11,0.15)', border: '1px solid rgba(245,158,11,0.4)',
                                      color: '#f59e0b', cursor: 'pointer',
                                    }}>
                                    Re-run with fixes ({rep.patch.failed_checks?.length} issues patched)
                                  </button>
                                )}
                              </div>
                            )
                          })()}
                          {/* ── END EVAL BLOCK ───────────────────────────────────────────────── */}
                        </div>
                      )
                    })}
                  </div>
                )}

              {/* Iterate controls */}
              <div style={{ background: 'var(--c-iter-bg)', border: '1px solid var(--c-border-card)', borderRadius: 12, overflow: 'hidden' }}>
                <div style={{ padding: '13px 16px 11px', borderBottom: '1px solid var(--c-border-inner)', display: 'flex', alignItems: 'center', gap: 8 }}>
                  <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--c-text1)' }}>Iterate</span>
                  <span style={{ fontSize: 12, color: 'var(--c-text5)' }}>Refine and run again</span>
                </div>
                <div style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 14 }}>
                  <div>
                    <div style={S.label}>Prompt Adjustment</div>
                    <textarea
                      value={iterPrompt !== '' ? iterPrompt : (formValues.prompt || '')}
                      onChange={e => setIterPrompt(e.target.value)}
                      rows={3} style={{ ...S.input, resize: 'none' }}
                      placeholder="Adjust your prompt…" />
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {[
                      { label: 'Subtle Variation',  desc: 'Same prompt, new random seed',         ov: {} },
                      { label: 'Adjusted Prompt',   desc: 'Use your edited prompt above',          ov: { prompt: iterPrompt || formValues.prompt } },
                      { label: 'More Steps',         desc: `+10 steps for higher quality`,          ov: { steps: Math.min((formValues.steps || 25) + 10, 50) } },
                    ].map(({ label, desc, ov }) => (
                      <button key={label} onClick={() => runPipeline(ov)}
                        style={{
                          background: 'var(--c-iter-btn)',
                          border: '1px solid var(--c-border-card)',
                          color: 'var(--c-text3)',
                          borderRadius: 8, padding: '10px 12px', cursor: 'pointer',
                          textAlign: 'left', fontFamily: 'inherit', transition: 'all 0.12s',
                          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                        }}
                        onMouseEnter={e => e.currentTarget.style.background = 'var(--c-iter-btn-hover)'}
                        onMouseLeave={e => e.currentTarget.style.background = 'var(--c-iter-btn)'}
                      >
                        <span style={{ fontSize: 13, fontWeight: 600 }}>{label}</span>
                        <span style={{ fontSize: 11, color: 'var(--c-text5)' }}>{desc}</span>
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            </>
          )})()}
        </div>{/* end inner layout */}
        </div>{/* end scroll container */}
      </div>

      {/* ── Settings popover ──────────────────────────────────────────────── */}
      {showSettings && (
        <div style={{
          position: 'fixed', top: 66, right: showHistory ? 436 : 16, zIndex: 60,
          width: 320,
          background: 'var(--c-modal)',
          border: '1px solid var(--c-glass-border)',
          borderRadius: 14,
          boxShadow: 'var(--c-shadow-popover)',
          padding: 20, fontFamily: 'inherit',
        }}>
          <div style={{ fontSize: 14, fontWeight: 700, color: 'var(--c-text1)', marginBottom: 14 }}>Server Settings</div>
          <div style={S.label}>Pipeline Server URL</div>
          <input value={serverUrl} onChange={e => setServerUrlInput(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && saveSettings()}
            placeholder="http://localhost:8765"
            style={{ ...S.input, fontFamily: 'monospace', fontSize: 12 }} />
          <div style={{ fontSize: 12, color: 'var(--c-text5)', marginTop: 7, lineHeight: 1.6 }}>
            Run <code style={{ color: 'var(--c-text4)' }}>python pipeline_server.py</code> then enter its address.
          </div>
          <div style={{ display: 'flex', gap: 8, marginTop: 14 }}>
            <button onClick={saveSettings} style={{ flex: 1, background: '#3d6de8', color: '#fff', border: 'none', borderRadius: 8, padding: '9px 0', fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: 'inherit' }}>
              Save &amp; Reconnect
            </button>
            <button onClick={() => setShowSettings(false)} style={{ background: 'transparent', border: '1px solid rgba(255,255,255,0.1)', color: 'var(--c-text4)', borderRadius: 8, padding: '9px 14px', fontSize: 13, cursor: 'pointer', fontFamily: 'inherit' }}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* ── Setup modal ───────────────────────────────────────────────── */}
      {showSetup && (
        <div style={{
          position: 'fixed', inset: 0, zIndex: 70,
          background: 'rgba(0,0,0,0.4)', backdropFilter: 'blur(6px)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
        }} onClick={e => { if (e.target === e.currentTarget) setShowSetup(false) }}>
          <div style={{
            width: 680, maxHeight: '85vh',
            background: 'var(--c-modal)',
            border: '1px solid var(--c-glass-border)',
            borderRadius: 18,
            boxShadow: 'var(--c-shadow-modal)',
            display: 'flex', flexDirection: 'column',
            fontFamily: 'inherit',
          }}>
            {/* Header */}
            <div style={{ padding: '20px 24px 16px', borderBottom: '1px solid var(--c-border-card)', flexShrink: 0 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <div>
                  <div style={{ fontSize: 16, fontWeight: 700, color: 'var(--c-text1)' }}>Dependencies &amp; Setup</div>
                  <div style={{ fontSize: 12, color: 'var(--c-text5)', marginTop: 3 }}>Custom nodes and models required for each pipeline stage</div>
                </div>
                <button onClick={() => setShowSetup(false)}
                  style={{ background: 'var(--c-glass)', border: '1px solid var(--c-border)', cursor: 'pointer', color: 'var(--c-text4)', width: 28, height: 28, borderRadius: 7, fontSize: 16, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>×</button>
              </div>
              <div style={{ marginTop: 14, display: 'flex', gap: 8, alignItems: 'flex-end' }}>
                <div style={{ flex: 1 }}>
                  <div style={{ ...S.label, marginBottom: 4 }}>ComfyUI Path</div>
                  <input value={setupPath} onChange={e => setSetupPath(e.target.value)}
                    onKeyDown={e => e.key === 'Enter' && saveComfyPath()}
                    placeholder="/Users/you/ComfyUI"
                    style={{ ...S.input, fontFamily: 'monospace', fontSize: 12 }} />
                </div>
                <button onClick={saveComfyPath}
                  style={{ padding: '10px 14px', background: 'var(--c-glass)', border: '1px solid var(--c-glass-border)', borderRadius: 8, color: 'var(--c-text2)', fontSize: 12, cursor: 'pointer', fontFamily: 'inherit', whiteSpace: 'nowrap' }}>
                  Set Path
                </button>
                <button onClick={loadSetup}
                  style={{ padding: '10px 12px', background: 'none', border: '1px solid var(--c-glass-border)', borderRadius: 8, color: 'var(--c-text4)', fontSize: 12, cursor: 'pointer', fontFamily: 'inherit' }}>
                  ↻
                </button>
              </div>
              {setupData && !setupData.comfy_path && (
                <div style={{ marginTop: 8, fontSize: 12, color: '#f59e0b' }}>
                  ⚠ ComfyUI path not auto-detected — enter it above to enable one-click installs.
                </div>
              )}
              {setupData?.hardware && (
                <div style={{ marginTop: 8, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  {setupData.hardware.cuda && <span style={{ fontSize: 10, padding: '2px 8px', borderRadius: 6, background: 'rgba(52,211,153,0.1)', border: '1px solid rgba(52,211,153,0.2)', color: '#34d399' }}>CUDA ✓</span>}
                  {setupData.hardware.mps  && <span style={{ fontSize: 10, padding: '2px 8px', borderRadius: 6, background: 'rgba(96,165,250,0.1)', border: '1px solid rgba(96,165,250,0.2)', color: '#60a5fa' }}>Apple Silicon MPS ✓</span>}
                  {!setupData.hardware.cuda && !setupData.hardware.mps && <span style={{ fontSize: 10, padding: '2px 8px', borderRadius: 6, background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.1)', color: 'var(--c-text4)' }}>CPU only</span>}
                </div>
              )}
            </div>

            {/* Requirements list */}
            <div style={{ flex: 1, overflowY: 'auto', padding: '12px 24px 24px' }}>
              {/* ── ComfyUI Engine card ─────────────────────────────────────── */}
              {(() => {
                const comfyTask   = taskStatuses['__comfyui__']
                const isInstalling = comfyTask?.status === 'running'
                const installDone  = comfyTask?.status === 'done'
                const installError = comfyTask?.status === 'error'
                const comfyFound   = setupData?.comfy_path
                const comfyConnected = setupData?.hardware  // health check passed if hardware populated
                return (
                  <div style={{
                    border: `1.5px solid ${comfyFound ? 'rgba(52,211,153,0.3)' : 'rgba(251,191,36,0.35)'}`,
                    borderRadius: 12, padding: '14px 16px', marginBottom: 20,
                    background: comfyFound ? 'rgba(52,211,153,0.05)' : 'rgba(251,191,36,0.05)',
                  }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
                      <div style={{
                        width: 8, height: 8, borderRadius: '50%', flexShrink: 0,
                        background: comfyFound ? '#22c55e' : '#f59e0b',
                        boxShadow: comfyFound ? '0 0 6px #22c55e' : 'none',
                      }} />
                      <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--c-text1)' }}>ComfyUI Engine</span>
                      {comfyFound && (
                        <span style={{ fontSize: 11, color: '#22c55e', marginLeft: 'auto' }}>installed ✓</span>
                      )}
                    </div>

                    {comfyFound ? (
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <span style={{ fontSize: 11, color: 'var(--c-text5)', fontFamily: 'monospace', flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{setupData.comfy_path}</span>
                        {!setupData.comfy_connected ? (
                          <button onClick={launchComfyUI} disabled={comfyLaunching} style={{
                            padding: '5px 12px', borderRadius: 7, flexShrink: 0,
                            background: 'rgba(96,165,250,0.15)', border: '1px solid rgba(96,165,250,0.3)',
                            color: '#60a5fa', fontSize: 11, fontWeight: 600, cursor: comfyLaunching ? 'default' : 'pointer', fontFamily: 'inherit',
                            opacity: comfyLaunching ? 0.6 : 1,
                          }}>{comfyLaunching ? 'Starting…' : '▶ Start ComfyUI'}</button>
                        ) : (
                          <span style={{ fontSize: 11, color: '#60a5fa', flexShrink: 0 }}>running ✓</span>
                        )}
                      </div>
                    ) : (
                      <>
                        <div style={{ fontSize: 12, color: 'var(--c-text4)', marginBottom: 10, lineHeight: 1.5 }}>
                          ComfyUI is the AI engine that powers all generation stages. Install it once and everything works locally — no cloud, no API keys.
                        </div>
                        {!isInstalling && !installDone && (
                          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                            <input
                              value={comfyInstallDir}
                              onChange={e => setComfyInstallDir(e.target.value)}
                              placeholder="~/ComfyUI"
                              style={{ ...S.input, flex: 1, fontFamily: 'monospace', fontSize: 12 }}
                            />
                            <button onClick={installComfyUI} style={{
                              padding: '8px 14px', borderRadius: 8, flexShrink: 0,
                              background: 'rgba(251,191,36,0.15)', border: '1px solid rgba(251,191,36,0.4)',
                              color: '#f59e0b', fontSize: 12, fontWeight: 700, cursor: 'pointer', fontFamily: 'inherit',
                            }}>Download &amp; Install</button>
                          </div>
                        )}
                        {(isInstalling || installDone || installError) && (
                          <div>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                              <div style={{ flex: 1, height: 6, borderRadius: 3, background: 'var(--c-glass)', overflow: 'hidden' }}>
                                <div style={{
                                  height: '100%', borderRadius: 3, transition: 'width 0.4s',
                                  background: installError ? '#f87171' : installDone ? '#22c55e' : '#f59e0b',
                                  width: `${comfyTask?.progress ?? 0}%`,
                                }} />
                              </div>
                              <span style={{ fontSize: 11, color: 'var(--c-text5)', flexShrink: 0 }}>{comfyTask?.progress ?? 0}%</span>
                            </div>
                            <div style={{
                              fontSize: 11, color: 'var(--c-text5)', fontFamily: 'monospace',
                              background: 'var(--c-glass)', borderRadius: 6, padding: '6px 8px',
                              maxHeight: 80, overflowY: 'auto', lineHeight: 1.5,
                            }}>
                              {(comfyTask?.log || []).slice(-6).map((l, i) => <div key={i}>{l}</div>)}
                            </div>
                            {installDone && (
                              <button onClick={launchComfyUI} disabled={comfyLaunching} style={{
                                marginTop: 8, padding: '7px 14px', borderRadius: 8, width: '100%',
                                background: 'rgba(96,165,250,0.15)', border: '1px solid rgba(96,165,250,0.3)',
                                color: '#60a5fa', fontSize: 12, fontWeight: 700, cursor: comfyLaunching ? 'default' : 'pointer', fontFamily: 'inherit',
                                opacity: comfyLaunching ? 0.6 : 1,
                              }}>{comfyLaunching ? 'Starting ComfyUI…' : '▶ Start ComfyUI'}</button>
                            )}
                          </div>
                        )}
                      </>
                    )}
                  </div>
                )
              })()}

              {/* ── Ollama / Gemma 3 card ─────────────────────────────────── */}
              {(() => {
                const ol = setupData?.ollama
                const olRunning = ol?.running
                const gemmaOk   = ol?.gemma_available
                const pulling   = ollamaPullTask?.status === 'running'
                const pullDone  = ollamaPullTask?.status === 'done'
                const pullError = ollamaPullTask?.status === 'error'
                const fullyReady = olRunning && gemmaOk
                return (
                  <div style={{
                    border: `1.5px solid ${fullyReady ? 'rgba(52,211,153,0.3)' : olRunning ? 'rgba(96,165,250,0.25)' : 'rgba(255,255,255,0.08)'}`,
                    borderRadius: 12, padding: '14px 16px', marginBottom: 20,
                    background: fullyReady ? 'rgba(52,211,153,0.05)' : 'var(--c-req-bg)',
                  }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
                      <div style={{
                        width: 8, height: 8, borderRadius: '50%', flexShrink: 0,
                        background: fullyReady ? '#22c55e' : olRunning ? '#60a5fa' : '#6b7280',
                        boxShadow: fullyReady ? '0 0 6px #22c55e' : 'none',
                      }} />
                      <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--c-text1)' }}>Ollama / Gemma 3</span>
                      <span style={{ fontSize: 10, color: 'var(--c-text5)', background: 'var(--c-glass)', padding: '1px 6px', borderRadius: 6, marginLeft: 2 }}>optional</span>
                      {fullyReady && <span style={{ fontSize: 11, color: '#22c55e', marginLeft: 'auto' }}>ready ✓</span>}
                      {olRunning && !gemmaOk && <span style={{ fontSize: 11, color: '#60a5fa', marginLeft: 'auto' }}>Ollama running — no Gemma model yet</span>}
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--c-text4)', lineHeight: 1.6, marginBottom: 10 }}>
                      Local LLM (free, runs on your machine). Gemma 3 reads your scene description and writes properly structured prompts for the AI — prevents style words like "spiderverse" from overriding character detail. ~3 GB one-time download.
                    </div>
                    {fullyReady ? (
                      <div style={{ fontSize: 11, color: 'var(--c-text5)' }}>
                        Models: {ol.models.join(', ')}
                      </div>
                    ) : !olRunning ? (
                      <div style={{ fontSize: 12, color: '#f59e0b', fontFamily: 'monospace' }}>
                        brew install ollama &amp;&amp; brew services start ollama
                      </div>
                    ) : (
                      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                        {!pulling && !pullDone && (
                          <button onClick={pullGemma3} style={{
                            padding: '6px 14px', borderRadius: 8,
                            background: 'rgba(96,165,250,0.15)', border: '1px solid rgba(96,165,250,0.35)',
                            color: '#60a5fa', fontSize: 12, fontWeight: 600, cursor: 'pointer', fontFamily: 'inherit',
                          }}>Download Gemma 3 (~3 GB)</button>
                        )}
                        {(pulling || pullDone || pullError) && (
                          <div style={{ flex: 1, minWidth: 200 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                              <div style={{ flex: 1, height: 5, borderRadius: 3, background: 'var(--c-glass)', overflow: 'hidden' }}>
                                <div style={{
                                  height: '100%', borderRadius: 3, transition: 'width 0.4s',
                                  background: pullError ? '#f87171' : pullDone ? '#22c55e' : '#60a5fa',
                                  width: `${ollamaPullTask?.progress ?? 0}%`,
                                }} />
                              </div>
                              <span style={{ fontSize: 11, color: 'var(--c-text5)', flexShrink: 0 }}>{ollamaPullTask?.progress ?? 0}%</span>
                            </div>
                            {ollamaPullTask?.log?.slice(-1)[0] && (
                              <div style={{ fontSize: 10, color: 'var(--c-text5)', fontFamily: 'monospace' }}>
                                {ollamaPullTask.log.slice(-1)[0]}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )
              })()}

              {!setupData ? (
                <div style={{ padding: 40, textAlign: 'center', color: 'var(--c-text5)' }}>Loading…</div>
              ) : (
                <>
                  {['concept','layout','refine','lighting','lipsync','sequence','mesh'].map(stageId => {
                    const reqs = setupData.requirements.filter(r => r.stage === stageId)
                    if (!reqs.length) return null
                    const stageDef = ALL_STAGES.find(s => s.id === stageId)
                    return (
                      <div key={stageId} style={{ marginTop: 20 }}>
                        <div style={{ fontSize: 10, color: stageDef?.color || '#6b7280', fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase', marginBottom: 8 }}>
                          {stageDef?.label || stageId} stage
                        </div>
                        {reqs.map(req => {
                          const hw            = setupData?.hardware || {}
                          // incompatible = requires cuda but user only has MPS/CPU
                          const incompatible  = req.hardware === 'cuda' && !hw.cuda
                          const task          = taskStatuses[req.id]
                          const running_      = task?.status === 'running'
                          const nodeOk        = req.node_ok === true
                          const nodeNA        = req.node_ok === null
                          const nodeConflict  = req.node_ok === 'needs_restart'
                          const dirInstalled  = req.dir_installed || nodeOk || nodeConflict
                          const modelsOk      = req.models.length === 0 || req.models.every(m => m.installed)
                          const pipOk         = !req.pip_deps?.length || req.pip_deps.every(p => p.installed)
                          // For model-only reqs (no check_node), installed = models present.
                          // For custom nodes, installed = dir present or node active.
                          const installed     = task?.status === 'done' || dirInstalled || nodeOk
                            || (nodeNA && req.type !== 'custom_node' && modelsOk)
                          const fullyOk       = installed && modelsOk && pipOk
                          return (
                            <div key={req.id} style={{
                              marginBottom: 8, padding: '12px 14px',
                              opacity: incompatible ? 0.4 : 1,
                              background: fullyOk ? 'rgba(34,197,94,0.06)' : 'var(--c-req-bg)',
                              border: `1px solid ${fullyOk ? 'rgba(34,197,94,0.2)' : task?.status === 'error' ? 'rgba(248,113,113,0.25)' : 'var(--c-req-border)'}`,
                              borderRadius: 10, display: 'flex', gap: 10, alignItems: 'flex-start',
                            }}>
                              <div style={{ fontSize: 15, color: incompatible ? 'var(--c-text6)' : fullyOk ? '#22c55e' : running_ ? '#60a5fa' : task?.status === 'error' ? '#f87171' : 'var(--c-text5)', marginTop: 1, flexShrink: 0 }}>
                                {incompatible ? '✗' : fullyOk ? '✓' : running_ ? '◌' : task?.status === 'error' ? '✗' : '○'}
                              </div>
                              <div style={{ flex: 1, minWidth: 0 }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                  <span style={{ fontSize: 13, fontWeight: 600, color: fullyOk ? '#22c55e' : 'var(--c-text2)' }}>{req.label}</span>
                                  {incompatible && <span style={{ fontSize: 10, color: '#f87171', background: 'rgba(248,113,113,0.1)', padding: '1px 6px', borderRadius: 6 }}>CUDA only — not compatible</span>}
                                  {!incompatible && req.type === 'custom_node' && (
                                    <span style={{ fontSize: 10, color: nodeOk && modelsOk ? '#22c55e' : nodeOk ? '#f59e0b' : nodeConflict ? '#f59e0b' : 'var(--c-text5)', background: 'rgba(255,255,255,0.04)', padding: '1px 6px', borderRadius: 6 }}>
                                      {nodeOk && modelsOk ? 'active ✓' : nodeOk ? 'active — install models' : nodeConflict ? 'installed — restart ComfyUI' : nodeNA ? '' : dirInstalled ? 'installed' : 'not installed'}
                                    </span>
                                  )}
                                </div>
                                <div style={{ fontSize: 12, color: 'var(--c-text5)', marginTop: 2, lineHeight: 1.5 }}>{req.desc}</div>
                                {(req.models.length > 0 || req.pip_deps?.length > 0) && (
                                  <div style={{ marginTop: 6, display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                                    {req.models.map(m => (
                                      <span key={m.name} style={{
                                        fontSize: 10, padding: '2px 7px', borderRadius: 6,
                                        background: m.installed ? 'rgba(34,197,94,0.1)' : 'var(--c-glass)',
                                        color: m.installed ? '#22c55e' : 'var(--c-text5)',
                                        border: `1px solid ${m.installed ? 'rgba(34,197,94,0.22)' : 'var(--c-glass-border)'}`,
                                      }}>
                                        {m.installed ? '✓ ' : ''}{m.name}{m.size_mb ? ` · ${m.size_mb} MB` : ''}
                                      </span>
                                    ))}
                                    {req.pip_deps?.map(p => (
                                      <span key={p.name} style={{
                                        fontSize: 10, padding: '2px 7px', borderRadius: 6,
                                        background: p.installed ? 'rgba(34,197,94,0.1)' : 'rgba(245,158,11,0.08)',
                                        color: p.installed ? '#22c55e' : '#f59e0b',
                                        border: `1px solid ${p.installed ? 'rgba(34,197,94,0.22)' : 'rgba(245,158,11,0.25)'}`,
                                      }}>
                                        {p.installed ? '✓ ' : '⚠ '}{p.name}
                                      </span>
                                    ))}
                                  </div>
                                )}
                                {running_ && (
                                  <div style={{ marginTop: 8 }}>
                                    <div style={{ height: 3, background: 'var(--c-progress-track)', borderRadius: 2 }}>
                                      <div style={{ height: '100%', width: `${task.progress || 0}%`, background: '#60a5fa', transition: 'width 0.5s', borderRadius: 2 }} />
                                    </div>
                                  </div>
                                )}
                                {task?.log?.length > 0 && (
                                  <div style={{ marginTop: 6, fontSize: 10, color: task.status === 'error' ? '#f87171' : 'var(--c-text5)', fontFamily: 'monospace', lineHeight: 1.6, maxHeight: 70, overflowY: 'auto', background: 'var(--c-log-bg)', padding: '5px 8px', borderRadius: 6 }}>
                                    {task.log.slice(-5).join('\n')}
                                  </div>
                                )}
                              </div>
                              <div style={{ flexShrink: 0, minWidth: 70, textAlign: 'right' }}>
                                {incompatible ? null
                                : fullyOk ? (
                                  <span style={{ fontSize: 11, color: '#22c55e', fontWeight: 600 }}>Done ✓</span>
                                ) : !running_ && !fullyOk && setupData?.comfy_path ? (
                                  <button onClick={() => installReq(req.id)}
                                    style={{ padding: '5px 12px', borderRadius: 7, background: 'rgba(61,109,232,0.15)', border: '1px solid rgba(61,109,232,0.35)', color: '#60a5fa', fontSize: 12, fontWeight: 600, cursor: 'pointer', fontFamily: 'inherit' }}>
                                    Install
                                  </button>
                                ) : task?.status === 'error' ? (
                                  <span style={{ fontSize: 11, color: '#f87171' }}>Failed</span>
                                ) : null}
                              </div>
                            </div>
                          )
                        })}
                      </div>
                    )
                  })}
                  <div style={{ marginTop: 20, padding: '12px 14px', background: 'rgba(245,158,11,0.07)', border: '1px solid rgba(245,158,11,0.18)', borderRadius: 10 }}>
                    <div style={{ fontSize: 12, color: '#f59e0b', lineHeight: 1.6 }}>
                      After installing custom nodes, <strong style={{ color: '#fbbf24' }}>restart ComfyUI</strong> so it can load them. Model files are available immediately without a restart.
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
