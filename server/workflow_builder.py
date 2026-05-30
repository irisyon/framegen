"""
Builds ComfyUI workflow dicts programmatically for each pipeline stage.

Each method returns a ComfyUI-compatible node graph dict (the "prompt" payload)
or None if prerequisites aren't met (e.g. no upstream image for a stage that
requires one).

Template placeholders are avoided entirely — everything is built as Python dicts
so types are always correct.
"""

import random
from typing import Optional


class WorkflowBuilder:

    def build(self, node_type: str, data: dict, upstream: dict) -> Optional[dict]:
        cfg  = data.get("config", {})
        mode = data.get("mode", "generate")

        # Pull the first upstream IMAGE / MESH output
        upstream_image = self._find(upstream, "image")
        upstream_mesh  = self._find(upstream, "mesh")

        dispatch = {
            "layout":    self._layout,
            "concept":   self._concept,
            "refine":    self._refine,
            "previs":    self._previs,
            "mesh":      self._mesh,
            "texture":   self._texture,
            "lighting":  self._lighting,
            "render":    self._render,
            "composite": self._composite,
            "effects":   self._composite,  # merged into composite
            "script":      self._script,
            "storyboard":  self._script,
            "audio":     self._media,
            "lipsync":   self._lipsync,
            "sequence":  self._sequence,
            "marketing": self._marketing,
        }
        fn = dispatch.get(node_type)
        if fn is None:
            return None
        return fn(cfg, mode, data, upstream_image, upstream_mesh)

    # ── Layout (handled by server — passes reference metadata to Concept) ────

    def _layout(self, cfg, mode, data, img, mesh):
        return None  # Server handles in _execute_layout()

    # ── Shared helpers ────────────────────────────────────────────────────────

    def _build_blend_chain(self, base, files_list, width, height, start_node=80):
        """
        Given a list of {filename, strength} dicts, load + scale each image and
        blend them sequentially with normalized weights.
        Returns the [final_node_id, 0] reference for the blended image tensor.
        """
        if not files_list:
            return None
        n = [start_node]
        def _next():
            nid = str(n[0]); n[0] += 1; return nid

        def _load_scale(fname):
            lid = _next(); sid = _next()
            base[lid] = {"class_type": "LoadImage", "inputs": {"image": fname}}
            base[sid] = {"class_type": "ImageScale",
                         "inputs": {"image": [lid, 0], "upscale_method": "lanczos",
                                    "width": width, "height": height, "crop": "disabled"}}
            return [sid, 0]

        if len(files_list) == 1:
            return _load_scale(files_list[0]["filename"])

        # Sequential normalized blending
        current = _load_scale(files_list[0]["filename"])
        cumulative = 1.0
        for item in files_list[1:]:
            strength   = float(item.get("strength", 0.5))
            cumulative += strength
            blend_f    = strength / cumulative
            next_img   = _load_scale(item["filename"])
            bid = _next()
            base[bid] = {"class_type": "ImageBlend",
                         "inputs": {"image1": current, "image2": next_img,
                                    "blend_factor": blend_f, "blend_mode": "normal"}}
            current = [bid, 0]
        return current

    # ── Concept ───────────────────────────────────────────────────────────────

    # Juggernaut XL v9-optimised style prefixes.
    # Each string ends with a comma so it concatenates cleanly with the user prompt.
    _STYLE_PRESETS = {
        "3d_render":  ("cinematic movie, hyperdetailed photography, 3D render, octane render, "
                       "cinema 4D, subsurface scattering, volumetric lighting, ray-traced shadows, "
                       "physically-based materials, ZBrush sculpt quality, 8K render,"),
        "stylized":   ("stylized character design, bold graphic shapes, strong silhouette, "
                       "clean cel-shading, vibrant saturated colors, exaggerated proportions, "
                       "professional 2D game concept art, thick outlines,"),
        "2d_flat":    ("2D flat design, vector illustration, clean geometric shapes, "
                       "bold ink outlines, graphic novel style, limited color palette, "
                       "negative space composition, editorial illustration,"),
        "realistic":  ("cinematic mid shot photo, hyperdetailed photography, skin details, "
                       "high-resolution image, shallow depth of field, natural lighting, "
                       "photorealistic, 8k, professional camera,"),
        "anime":      ("anime key visual, Japanese animation studio quality, clean ink line art, "
                       "cel-shaded coloring, high-detail character design, expressive eyes, "
                       "production-ready anime art, dynamic pose,"),
        "painterly":  ("concept art, matte painting, digital oil painting, painterly brushwork, "
                       "cinematic lighting, film concept art, in the style of a senior concept "
                       "artist at a major VFX studio, high-contrast values,"),
        "sketch":     ("professional concept sketch, pencil line art, varying line weight, "
                       "clean construction lines, architectural precision, hand-drawn character "
                       "design, clear form language, production-ready sketch,"),
        "pixel_art":  ("pixel art, 16-bit sprite, clean dithering, limited color palette, "
                       "retro game asset, crisp pixel edges, SNES-era style,"),
        "stop_motion": ("stop motion animation, claymation aesthetic, clay figure with visible "
                        "clay texture and subtle fingerprint impressions, handmade miniature set, "
                        "Laika Studios production quality, practical warm tungsten lighting, "
                        "shallow depth of field macro photography, lovingly crafted physical puppet, "
                        "textured fabric and felt costume materials, articulated armature figure, "
                        "miniature practical set with forced perspective, warm rich saturated color, "
                        "tactile handmade quality, physical model photography,"),
    }

    # Named IP style → neutral aesthetic descriptors (avoids character bleed-through from training data)
    _STYLE_AESTHETICS = {
        # ── Comic / Animation ─────────────────────────────────────────────────
        "spider-verse":    "vibrant neon urban color palette, flat cel-shaded fills, bold ink outline technique, pop art color contrast, animated graphic novel aesthetic, urban street art energy",
        "spiderman":       "flat cel-shaded color fills, bold ink outlines, pop art color palette, graphic novel technique",
        "spider man":      "flat cel-shaded color fills, bold ink outlines, pop art color palette, graphic novel technique",
        "batman":          "dark gothic noir aesthetic, deep dramatic shadows, gritty urban night, dark knight visual language, DC comic book style",
        "dark knight":     "dark gothic noir aesthetic, deep dramatic shadows, gritty urban night, brooding cinematic lighting",
        "superman":        "clean primary colors, cape hero silhouette framing, bold graphic composition, DC comic book style",
        "marvel":          "bold comic book illustration, dynamic poses, cel-shaded colors, graphic novel art style",
        "dc comics":       "bold comic book illustration, graphic novel style, dramatic lighting, superhero composition",
        "naruto":          "Japanese anime style, clean black outlines, expressive faces, action-oriented composition, chakra energy effects",
        "one piece":       "bold cartoon anime style, exaggerated proportions, clean ink outlines, vibrant flat colors",
        "dragonball":      "80s anime style, bold outlines, energy aura effects, dynamic action poses, retro animation aesthetic",
        "attack on titan": "dark seinen manga aesthetic, detailed ink linework, realistic proportions, gritty military composition",
        "demon slayer":    "Taisho-era Japanese aesthetic, bold watercolor washes, high-detail linework, dynamic motion blur, vibrant jewel tones",
        "jujutsu kaisen":  "modern shonen manga aesthetic, heavy crosshatch shadows, bold contrast, intense expression composition",
        "ghibli":          "Studio Ghibli painterly aesthetic, soft watercolor backgrounds, warm natural lighting, hand-drawn warmth, lush detailed environments",
        "miyazaki":        "Studio Ghibli painterly aesthetic, soft watercolor backgrounds, warm natural lighting, hand-drawn warmth",
        "pixar":           "3D animated film aesthetic, subsurface skin scattering, expressive stylized realism, warm Pixar lighting, cinematic 3D render",
        "disney":          "hand-drawn Disney animation aesthetic, clean expressive lines, warm saturated colors, storybook illustration",
        "dreamworks":      "3D animated feature aesthetic, bold stylized realism, dramatic cinematic lighting, expressive character design",
        "anime":           "Japanese anime style, clean line art, cel-shaded colors, expressive character design",
        "manga":           "black and white manga illustration, bold ink lines, hatching shadows, expressive panel composition",
        "looney tunes":    "classic cartoon style, rubber hose animation, bold outlines, slapstick exaggerated poses, vintage Technicolor palette",
        "simpsons":        "flat cartoon animation, bold black outlines, bright saturated palette, simple graphic shapes",
        "south park":      "crude cut-out paper animation style, flat shapes, limited color palette, simple cartoon aesthetic",
        "rick and morty":  "adult animation cartoon style, bold outlines, vibrant palette, sci-fi absurdist aesthetic",
        "avatar":          "blue bioluminescent world aesthetic, organic alien flora, Pandora jungle environment, James Cameron cinematic scope",
        "arcane":          "painterly digital concept art, loose expressive brushwork, textured impasto technique, steampunk architecture, moody atmospheric lighting",
        # ── Film & Cinematography ────────────────────────────────────────────
        "blade runner":    "neo-noir cyberpunk aesthetic, rain-soaked neon reflections, deep teal and orange palette, atmospheric haze, dystopian urban",
        "cyberpunk":       "neon-lit urban dystopia, holographic UI elements, rain reflections, high contrast night photography, futuristic noir",
        "wes anderson":    "symmetrical composition, pastel color palette, whimsical flat light, storybook staging, dollhouse perspective",
        "film noir":       "high contrast black and white, deep shadow pools, venetian blind shadow patterns, chiaroscuro lighting, 1940s cinematic",
        "spaghetti western": "sun-baked arid landscape, extreme close-up faces, dusty desaturated palette, Sergio Leone wide framing",
        "kubrick":         "one-point perspective corridor composition, cold clinical symmetry, wide-angle distortion, eerie overhead lighting",
        "horror film":     "deep shadow, unsettling negative space, practical lens flare, grainy film texture, desaturated muted palette",
        "blockbuster":     "IMAX-scale epic framing, high-contrast color grading, lens flare, large-scale action composition, Hollywood cinematic",
        "indie film":      "natural window light, handheld intimacy, shallow focus, warm film grain, muted color grade",
        "tarantino":       "dynamic dialogue framing, strong color saturation, pulp aesthetic, 70mm film grain, stylized pop-culture composition",
        # ── Photography Styles ───────────────────────────────────────────────
        "film photography":  "35mm film grain, kodak color profile, organic vignette, halation glow, warm analog palette",
        "kodak":             "Kodak Portra 400 film grain, warm skin tone accuracy, subtle shadow lift, analog photographic aesthetic",
        "fujifilm":          "Fujifilm color science, cool teal shadows, natural skin tones, crisp detail, analog film aesthetic",
        "lomography":        "heavy vignette, saturated cross-process colors, light leaks, dreamy soft edges, alternative film process",
        "studio portrait":   "controlled studio lighting, seamless background, Rembrandt or beauty dish setup, sharp focus on eyes, commercial portrait",
        "street photography": "candid moment capture, available light, f8 zone focus, black and white or desaturated, documentary realism",
        "fashion editorial":  "high-key fashion photography, bold styling, Vogue editorial composition, dramatic lighting, couture aesthetic",
        "macro photography":  "extreme close-up, shallow depth of field, fine surface detail, out-of-focus bokeh background",
        "golden hour":        "warm backlit sun, long shadow, golden rim light, hazy atmospheric glow, sunset silhouette",
        "astrophotography":   "milky way star field, deep sky long exposure, blue-purple cosmic palette, foreground silhouette",
        # ── Fine Art & Painting ──────────────────────────────────────────────
        "impressionist":    "loose painterly brushwork, light and atmosphere over form, dappled sunlight, en plein air color, Monet visual quality",
        "oil painting":     "thick impasto texture, rich layered glazing, old master chiaroscuro, museum quality fine art, detailed brushwork",
        "watercolor":       "translucent washes, soft wet edges, paper texture showing through, delicate tonal transitions, botanical illustration quality",
        "baroque":          "dramatic Caravaggio chiaroscuro, theatrical spotlighting from above, rich oil painting texture, classical composition",
        "renaissance":      "sfumato soft edges, golden ratio composition, classical drapery, warm chestnut palette, old master oil technique",
        "surrealism":       "dreamlike illogical juxtapositions, hyperreal surface textures, Dali or Magritte compositional language, impossible scale",
        "art nouveau":      "flowing organic lines, stylized botanical motifs, decorative border elements, Alphonse Mucha poster aesthetic",
        "art deco":         "geometric symmetry, bold angular shapes, gold and black palette, stylized elegance, 1920s graphic design",
        "expressionism":    "distorted emotive forms, heavy visible brushwork, unnatural colors for emotional effect, raw psychological intensity",
        "ukiyo-e":          "Japanese woodblock print aesthetic, flat color fills, bold outline, Mt Fuji wave composition language, Hokusai visual style",
        "concept art":      "professional concept art, VFX studio quality, detailed environment design, cinematic framing, keyframe illustration",
        "matte painting":   "photorealistic matte painting, blended photography and paint, vast scale landscape, VFX plate background quality",
        # ── Game Engine / 3D Styles ──────────────────────────────────────────
        "unreal engine":    "Unreal Engine 5 Lumen global illumination, photorealistic PBR materials, nanite mesh detail, volumetric atmosphere",
        "octane render":    "Octane path-trace global illumination, subsurface skin scattering, physically accurate caustics, soft HDRI lighting",
        "blender":          "Cycles render, clean PBR node material, edge bevels, depth of field, soft area light quality",
        "game ui":          "clean flat UI design, icon grid layout, minimal interface, game HUD aesthetic, readable typography",
        "low poly":         "low polygon geometric forms, flat face shading, no texture detail, clean geometric aesthetic, indie game style",
        "voxel":            "voxel cube geometry, Minecraft aesthetic, isometric view, clean block palette",
        # ── Stop Motion / Claymation ─────────────────────────────────────────
        "stop motion":      "stop motion claymation aesthetic, clay figure texture, handmade miniature set, Laika Studios visual quality, practical tungsten lighting, shallow macro depth of field, tactile handcrafted feel",
        "claymation":       "claymation stop motion style, visible clay surface texture, thumbprint impressions on clay, handmade miniature set, physical puppet photography, warm practical lighting",
        "coraline":         "Laika Studios stop motion aesthetic, button-eyed doll-like figure, dark whimsical handmade world, rich jewel tone color palette, deep shadows, intricate miniature set details",
        "kubo":             "Laika Studios stop motion quality, origami paper textures, warm lantern lighting, feudal Japan aesthetic, handcrafted tactile feel, rich earth tones",
        "fantastic mr fox": "Wes Anderson stop motion aesthetic, textured knit and fur puppet materials, symmetrical dollhouse set design, warm autumnal earthy palette, practical tungsten light",
        "nightmare before christmas": "Tim Burton stop motion aesthetic, exaggerated gothic character proportions, twisted spindly limbs, black and white desaturated palette with accent color, Halloween town setting",
        "wallace and gromit": "Aardman claymation style, white clay character with visible fingerprints, homely British domestic setting, warm soft lighting, cheerful practical model photography",
        "aardman":          "Aardman Animation claymation style, textured white clay figures, warm domestic practical lighting, charming handmade model set, British cozy aesthetic",
        "laika":            "Laika Studios stop motion quality, highly detailed miniature set, complex puppet articulation, rich color palette, moody atmospheric practical lighting",
    }

    # Characters to exclude per named style (prevent character bleed into positive prompt)
    _STYLE_CHAR_EXCLUSIONS = {
        "spider-verse":    "spider-man, spiderman, miles morales, peter parker, gwen stacy, spider symbol, web shooter, superhero mask, superhero costume, superhero suit, red blue suit, black red suit, web pattern, web slinger, spider web, spider logo, masked superhero, any superhero, comic book hero, marvel superhero, marvel character",
        "spiderman":       "spider-man, spiderman, miles morales, peter parker, gwen stacy, spider symbol, superhero mask, superhero costume, web pattern, spider web, superhero suit, marvel character",
        "spider man":      "spider-man, spiderman, miles morales, peter parker, spider symbol, superhero mask, superhero costume, web pattern, spider web",
        "batman":          "batman, bruce wayne, joker, harley quinn, bat symbol, batman mask, batman costume, dc character",
        "dark knight":     "batman, bruce wayne, batman costume, batman mask",
        "superman":        "superman, clark kent, cape symbol, superman costume, kryptonite",
        "marvel":          "spider-man, iron man, captain america, thor, avengers costume, marvel superhero",
        "dc comics":       "batman, superman, wonder woman, dc superhero costume",
        "naruto":          "naruto uzumaki, sasuke, sakura, headband, naruto costume, ninja village symbol",
        "one piece":       "luffy, zoro, nami, straw hat crew, one piece character, devil fruit user",
        "dragonball":      "goku, vegeta, gohan, saiyan, dragonball character, super saiyan",
        "attack on titan": "eren, mikasa, levi, survey corps cape, ODM gear, titan body",
        "demon slayer":    "tanjiro, nezuko, zenitsu, inosuke, demon slayer uniform, nichirin blade",
        "jujutsu kaisen":  "itadori, gojo, megumi, tokyo jujutsu high uniform, cursed spirit",
        "pixar":           "woody, buzz lightyear, nemo, pixar character, toy story, finding nemo",
        "disney":          "mickey mouse, disney princess, cinderella, disney character",
        "avatar":          "na'vi character, avatar blue alien, jake sully, neytiri, pandora human avatar",
        "arcane":          "jinx, vi, jayce, victor, league of legends character, hextech device",
        "blade runner":    "rick deckard, blade runner character, replicant",
        "coraline":        "coraline jones, other mother, beldam, other father, wybie, button eyes coraline character",
        "kubo":            "kubo character, monkey, beetle, sisters, moon king, specific kubo character",
        "fantastic mr fox": "mr fox, badger, ash, kristofferson, boggis bunce bean, specific roald dahl character",
        "nightmare before christmas": "jack skellington, sally, zero dog, oogie boogie, lock shock barrel, specific character",
        "wallace and gromit": "wallace, gromit, feathers mcgraw, specific aardman character",
    }

    # Per-style negative prompts targeted at each style's specific failure modes.
    # Every entry includes prop-coherence terms so hallucinated fill objects are suppressed globally.
    _PROP_COHERENCE_NEG = (
        "unrecognizable objects, undefined props, blurry background shapes, "
        "generic clutter blobs, indistinct furniture, vague silhouettes, "
        "placeholder objects, shapeless forms"
    )
    _STYLE_NEGATIVES = {
        "3d_render":  ("2D flat, hand-drawn, painterly, sketch, blurry, low poly, amateur 3D, "
                       "watermark, text, deformed, bad topology, floating geometry, "
                       + _PROP_COHERENCE_NEG),
        "stylized":   ("photorealistic, blurry, muddy colors, complex background, "
                       "overdetailed, thin lines, monochrome, watermark, "
                       + _PROP_COHERENCE_NEG),
        "2d_flat":    ("photorealistic, 3D render, painterly, blurry, gradient, texture, "
                       "drop shadow, complex shading, watermark, "
                       + _PROP_COHERENCE_NEG),
        "realistic":  ("fake eyes, deformed eyes, bad eyes, cgi, airbrushed, "
                       "digital painting, illustration, blurry, watermark, text, extra fingers, "
                       + _PROP_COHERENCE_NEG),
        "anime":      ("realistic photography, western art style, bad anatomy, extra fingers, "
                       "mutated hands, deformed, blurry, low quality, watermark, "
                       + _PROP_COHERENCE_NEG),
        "painterly":  ("photorealistic photography, vector art, flat colors, blurry, "
                       "overworked, muddy colors, watermark, text, "
                       + _PROP_COHERENCE_NEG),
        "sketch":     ("color, photorealistic, 3D render, messy lines, blurry, "
                       "overrendered, digital painting, watermark, "
                       + _PROP_COHERENCE_NEG),
        "pixel_art":  ("anti-aliasing, blurry, photorealistic, high resolution, smooth gradients, "
                       "realistic, watermark, "
                       + _PROP_COHERENCE_NEG),
        "stop_motion": ("photorealistic photography, smooth CGI, digital 3D render, cel animation, "
                        "flat 2D, hand-drawn illustration, plastic smooth texture, glossy, airbrushed, "
                        "computer generated, Disney CGI, Pixar smooth, blurry, watermark, "
                        + _PROP_COHERENCE_NEG),
        "":           ("blurry, low quality, watermark, text, deformed, bad anatomy, "
                       "extra fingers, mutated hands, ugly, low res, jpeg artifacts, "
                       + _PROP_COHERENCE_NEG),
    }

    # Environment → characteristic recognizable props.
    # When a space is detected, inject its typical contents so the model fills empty
    # area with named, coherent objects instead of undefined blobs.
    # Trigger is checked against lowercased prompt; first match wins.
    _ENV_PROPS: list[tuple[str, str]] = [
        ("rotunda",           "polished marble floor, stone columns, high domed ceiling, walls curving gently left and right, horizontal view across the round room, no fisheye, no tunnel"),
        ("cylindrical room",  "round room interior, walls curving to the left and right, flat floor, eye-level horizontal view, NOT a tunnel or tube"),
        ("circular chamber",  "round chamber interior, stone walls curving on both sides, flat stone floor, horizontal view looking across the chamber"),
        ("corridor",          "tiled floor with grout lines, parallel walls with baseboards, ceiling panels, wall sconces, receding perspective"),
        ("hallway",           "carpeted or tiled floor, framed artwork on walls, ceiling light fixtures, door frames"),
        ("warehouse",         "poured concrete floor, metal shelving racks, exposed steel ceiling beams, industrial pendant lights, loading dock"),
        ("office",            "office desks with computer monitors, ergonomic chairs, ceiling fluorescent panels, floor carpet tiles, whiteboards"),
        ("laboratory",        "stainless steel benches, glass beakers and equipment, overhead fluorescent strip lights, tiled floor, fume hoods"),
        ("arena",             "stadium seating with individual seats, overhead floodlights, sports court floor or grass field, score display boards"),
        ("forest",            "tree trunks with visible bark texture, forest floor with fallen leaves and roots, canopy filtering dappled light"),
        ("dungeon",           "rough stone block walls, iron torch sconces, flagstone floor, iron bars, water stains on stone"),
        ("rooftop",           "flat gravel rooftop surface, low parapet walls, HVAC units, city skyline in background, open sky"),
        ("street",            "asphalt road with lane markings, concrete sidewalk with curb, streetlight poles, shop facades"),
        ("apartment",         "hardwood or laminate floor, baseboards, window with curtains, couch, coffee table, ceiling light fixture"),
        ("castle",            "stone block walls with mortar lines, arched Gothic windows, tapestries on walls, stone floor, fireplace"),
        ("spaceship",         "metallic grated floor panels, illuminated control console with screens, overhead strip lights, bulkhead walls with rivets"),
    ]

    # Object visual vocabulary: maps common scripted nouns/events to how they look.
    # Applied before camera framing so the model knows what it's drawing.
    _VISUAL_VOCAB: list[tuple[str, str]] = [
        # Architectural spaces — use structural vocabulary the model associates with curved-wall interiors.
        # AVOID: "cylindrical" (triggers tunnel), "circular frame" (triggers fisheye), "looking through circle" (portal).
        # USE: bilateral wall curvature, flat floor, horizontal eye level — what a round room actually looks like.
        ("rotunda interior",        "round building interior, gently curving walls visible left and right, flat floor underfoot, horizontal view across the room, dome visible above"),
        ("circular room",           "round building interior, walls curving gently to the left and right, flat floor, horizontal eye-level view across the space, no tunnel, no portal, no circular frame"),
        ("round room",              "interior of a round building, curved walls on both sides, flat floor, looking horizontally across the room"),
        ("circular chamber",        "round stone chamber interior, curved stone walls left and right, flat stone floor, horizontal view"),
        # Announcements / audio systems
        ("announcement turns on",   "wall-mounted PA speaker emitting a pulse of light, overhead intercom system"),
        ("announcement",            "wall-mounted public address speaker, intercom system"),
        ("pa system",               "ceiling-mounted speaker array, public address hardware"),
        # Motion / action
        ("scrambling",              "figures in motion, dynamic running, chaotic movement"),
        ("running",                 "figures mid-stride, kinetic energy, motion blur"),
        ("shot rings out",          "sudden flash of light, dramatic reactive figures, shock moment"),
        # Circular group arrangements
        ("circular formation",      "people arranged in a perfect ring, equally spaced, bird's-eye visible arrangement"),
        ("figures arranged in a ring", "even circle of standing figures, visible from wide angle"),
        # Environments
        ("corridor",                "long hallway with visible floor, parallel walls, perspective depth"),
        ("stairwell",               "concrete staircase with metal railings, visible steps receding upward"),
        ("rooftop",                 "flat rooftop surface, city skyline background, open sky"),
    ]

    def _expand_object_vocabulary(self, prompt: str) -> str:
        """Augment the prompt with visual descriptors for scripted objects and environment props.

        Two passes:
        1. Event/object vocabulary — maps scripted language to how things look
           (e.g. "announcement turns on" → PA speaker with light pulse).
        2. Environment props — when a space type is detected, inject its named,
           recognizable contents so the model fills empty area with coherent objects
           instead of undefined blobs (e.g. "rotunda" → marble floor, stone columns).
        """
        low = prompt.lower()
        additions = []

        # Pass 1: scripted events / object nouns (longer triggers checked first to avoid sub-matches)
        matched_triggers: list[str] = []
        for trigger, visual in sorted(self._VISUAL_VOCAB, key=lambda x: -len(x[0])):
            already_covered = any(trigger in mt for mt in matched_triggers)
            if trigger in low and visual.split(",")[0].strip() not in low and not already_covered:
                additions.append(visual)
                matched_triggers.append(trigger)

        # Pass 2: environment-specific props (first match wins)
        for trigger, props in self._ENV_PROPS:
            if trigger in low and props.split(",")[0].strip() not in low:
                additions.append(props)
                break  # one environment match is enough

        if additions:
            return prompt + ", " + ", ".join(additions)
        return prompt

    @staticmethod
    def _cap(text: str, max_chars: int = 380) -> str:
        """Trim a comma-delimited prompt to fit within ~77 CLIP tokens (~380 chars).

        Cuts at the last comma before the limit so we never cut mid-phrase.
        Preserves attention-weight syntax like (word:1.3) — trims whole clauses.
        """
        if len(text) <= max_chars:
            return text
        cut = text[:max_chars].rfind(",")
        return text[:cut].rstrip() if cut > 0 else text[:max_chars]

    def _enhance_concept_prompt(self, raw: str, style: str, output_mode: str, skip_framing: bool = False) -> str:
        """
        Auto-expand a sparse user prompt into a structured professional concept art prompt.
        Adds camera framing, material cues, and quality tokens based on detected subject type
        and chosen style, without overwriting explicit user intent.
        """
        if not raw.strip():
            return raw

        # Expand scripted object nouns to their visual equivalents before framing
        raw = self._expand_object_vocabulary(raw)
        low = raw.lower()

        # Detect subject category for appropriate camera framing
        is_character = any(w in low for w in [
            'character', 'person', 'man', 'woman', 'warrior', 'hero', 'villain', 'creature',
            'monster', 'figure', 'humanoid', 'knight', 'mage', 'wizard', 'rogue', 'elf',
            'orc', 'alien', 'robot', 'cyborg', 'soldier', 'fighter', 'dragon', 'beast',
        ])
        is_environment = any(w in low for w in [
            'scene', 'environment', 'landscape', 'city', 'forest', 'dungeon', 'castle',
            'world', 'setting', 'location', 'exterior', 'interior', 'street', 'sky',
            'mountain', 'ocean', 'space', 'ruins', 'village', 'arena', 'temple',
        ])
        is_vehicle = any(w in low for w in [
            'car', 'ship', 'vehicle', 'mech', 'robot', 'armor', 'suit', 'aircraft',
            'spaceship', 'bike', 'tank', 'weapon', 'sword', 'gun', 'prop',
        ])

        # Already has camera / framing keywords — don't add more
        has_framing = any(w in low for w in [
            'full body', 'portrait', 'close-up', 'medium shot', 'wide shot',
            'overhead', 'low angle', '3/4', 'front view', 'side view',
            'first-person', 'first person', 'pov shot', 'subjective camera',
        ])

        # Detect POV / perspective shot
        is_pov = any(w in low for w in [
            'protagonist\'s eye level', 'protagonist\'s standing eye',
            'looking through protagonist', 'through protagonist eyes',
            'looking out', 'from her perspective', 'from his perspective',
            'first-person pov', 'first person pov', 'pov shot', 'subjective camera',
        ])

        # Detect group / ensemble scene and extract explicit count if present
        is_group = any(w in low for w in [
            'group of', 'ensemble', 'crowd', 'gathering', 'several figures',
            'figures arranged', 'people arranged', 'circular formation', 'figures in a ring',
            'eight figures', 'eight people', 'eight distinct',
        ])

        import re as _re_local
        _count_match = _re_local.search(r'\((\d+)\s+(?:people|figures|persons|characters)', low) \
                    or _re_local.search(r'group of (\d+)', low) \
                    or _re_local.search(r'(\d+)\s+figures', low)
        _group_n = int(_count_match.group(1)) if _count_match else 0

        # Camera / composition prefix.
        # Skipped entirely when skip_framing=True (layout sketch ControlNet is active —
        # the sketch encodes composition; text framing just adds noise).
        # "first-person POV" / "subjective camera" trigger tunnel/portal in SD training data;
        # use "standing eye level" instead.
        if skip_framing or has_framing:
            framing = ""
        elif is_pov and is_group:
            n_str = str(_group_n) if _group_n else "several"
            framing = (f"standing eye-level view looking across the room, "
                       f"{n_str} figures visible ahead and to the sides, wide interior shot,")
        elif is_pov:
            framing = "standing eye-level view, looking horizontally across the interior space, camera at person height,"
        elif is_group:
            n_str = str(_group_n) if _group_n else "multiple"
            framing = f"wide establishing shot, {n_str} figures visible, ensemble composition,"
        elif is_character and output_mode == "single":
            framing = "full body, 3/4 view, dynamic pose,"
        elif is_environment:
            framing = "wide establishing shot, cinematic composition,"
        elif is_vehicle:
            framing = "3/4 studio view, product render angle,"
        else:
            framing = ""

        # Material + quality suffix per style
        quality_suffix = {
            "3d_render":  "intricate surface details, physically accurate materials, sharp focus",
            "stylized":   "strong silhouette, clean edges, professional game art quality",
            "2d_flat":    "clean vector quality, consistent stroke weight",
            "realistic":  "skin texture detail, sharp focus, high resolution",
            "anime":      "clean line art, production-ready, on-model",
            "painterly":  "masterful brushwork, strong value structure, film production quality",
            "sketch":     "confident line weight variation, clear form planes",
            "pixel_art":  "crisp pixels, on-grid placement",
            "":           "intricate details, sharp focus, high resolution, cinematic",
        }.get(style, "intricate details, sharp focus, high resolution")

        parts = [p for p in [framing, raw.strip(), quality_suffix] if p]
        return " ".join(parts)

    def _resolve_style(self, raw_prompt: str, char_anchor: str, scene_anchor: str):
        """
        Translate a named style reference to neutral aesthetic descriptors and
        character exclusion negatives. Returns (exclusion_neg, style_clause, char_anchor, scene_anchor, merged_raw).
        """
        style_exclusion_negative = ""
        style_clause = raw_prompt  # default: pass through as-is

        if raw_prompt and (char_anchor or scene_anchor):
            raw_low = raw_prompt.lower()
            matched_key = next((k for k in self._STYLE_AESTHETICS if k in raw_low), None)
            if matched_key:
                style_clause = self._STYLE_AESTHETICS[matched_key]
                style_exclusion_negative = self._STYLE_CHAR_EXCLUSIONS.get(matched_key, "")
            else:
                style_clause = f"visual aesthetic inspired by {raw_prompt}"
            if char_anchor:
                # Explicit attention weight (1.3) anchors the character before style associations kick in
                char_anchor = f"(({char_anchor}:1.3))"

        # BREAK resets CLIP cross-attention context between blocks.
        # Put character/scene first so identity tokens get max attention weight;
        # style clause after BREAK so it doesn't dilute the subject.
        char_scene = ", ".join(p for p in [char_anchor, scene_anchor] if p)
        if char_scene and style_clause and style_clause != raw_prompt:
            merged_raw = f"{char_scene} BREAK {style_clause}"
        else:
            merged_raw = ", ".join(p for p in [char_anchor, scene_anchor, style_clause] if p)
        return style_exclusion_negative, style_clause, char_anchor, scene_anchor, merged_raw

    def build_concept_prompt(self, cfg: dict, narrative_context: dict) -> dict:
        """
        Build and return the positive + negative prompt that would be sent to the model
        for a concept node, given config and upstream narrative_context.
        Returns {"positive": str, "negative": str, "translated_style": str | None, "matched_style": str | None}.
        """
        subject    = cfg.get("subject",       "").strip()
        scene      = cfg.get("scene",         "").strip()
        raw_prompt = cfg.get("prompt",        "").strip()
        nc_char    = (narrative_context or {}).get("character", "").strip()
        nc_scene   = (narrative_context or {}).get("scene",     "").strip()
        char_anchor  = subject or nc_char
        scene_anchor = scene or nc_scene

        # Detect style translation
        matched_style = None
        translated_style = None
        raw_low = raw_prompt.lower()
        matched_key = next((k for k in self._STYLE_AESTHETICS if k in raw_low), None) if raw_prompt and (char_anchor or scene_anchor) else None
        if matched_key:
            matched_style    = matched_key
            translated_style = self._STYLE_AESTHETICS[matched_key]

        excl_neg, style_clause, char_anchor, scene_anchor, merged_raw = \
            self._resolve_style(raw_prompt, char_anchor, scene_anchor)

        style_preset = cfg.get("style_preset", "")
        output_mode  = cfg.get("output_mode",  "single")
        enhanced     = self._enhance_concept_prompt(merged_raw, style_preset, output_mode)

        if style_preset and style_preset in self._STYLE_PRESETS:
            positive = self._STYLE_PRESETS[style_preset] + " " + enhanced
        else:
            positive = ("cinematic movie, hyperdetailed photography, " + enhanced) if enhanced else \
                       "cinematic movie, hyperdetailed photography, detailed concept art"

        if output_mode == "stylesheet":
            positive = ("character model sheet, multiple views, front view back view side view 3/4 view, "
                        "turnaround reference sheet, white background, clean lines, " + positive)

        user_negative = cfg.get("negative_prompt", "").strip()
        negative = user_negative if user_negative else self._STYLE_NEGATIVES.get(style_preset, self._STYLE_NEGATIVES[""])
        if excl_neg:
            negative = f"{negative}, {excl_neg}"

        return {
            "positive": positive,
            "negative": negative,
            "translated_style": translated_style,
            "matched_style": matched_style,
        }

    # Best model for each style — overridden if user explicitly picks one
    _STYLE_MODEL = {
        "realistic": "RealVisXL_V4.0.safetensors",
    }

    def _concept(self, cfg, mode, data, img, mesh):
        user_model   = cfg.get("checkpoint") or cfg.get("model")
        model        = user_model or self._STYLE_MODEL.get(
                           cfg.get("style_preset", ""), "Juggernaut-XL_v9.safetensors"
                       )
        # Build a structured prompt from Subject + Scene + Additional Details
        # (injected by server from Story Brief) + user's free-text prompt
        subject      = cfg.get("subject",          "").strip()
        scene        = cfg.get("scene",            "").strip()
        raw_prompt   = cfg.get("prompt",           "").strip()
        nc           = data.get("narrative_context", {})
        nc_char      = nc.get("character", "").strip()
        nc_scene     = nc.get("scene",     "").strip()

        # Mood and camera_style propagated from Story Brief — add conditioning terms
        mood         = cfg.get("mood",         nc.get("mood",         "")).strip()
        camera_style = cfg.get("camera_style", nc.get("camera_style", "")).strip()

        _MOOD_TERMS = {
            "cinematic":  "epic cinematic composition, dramatic framing, film quality",
            "dramatic":   "high contrast dramatic lighting, tense emotional atmosphere",
            "dreamlike":  "surreal dreamlike quality, soft ethereal haze, painterly",
            "gritty":     "gritty raw aesthetic, desaturated, textured, harsh light",
            "euphoric":   "bright vibrant energy, saturated pop colors, joyful light",
            "horror":     "dark unsettling atmosphere, deep shadows, horror film aesthetic",
            "whimsical":  "whimsical playful warmth, soft illustrative light, storybook",
        }
        _CAMERA_TERMS = {
            "smooth":     "smooth stabilized composition, polished framing",
            "handheld":   "handheld documentary intimacy, natural movement energy",
            "dolly":      "slow cinematic dolly push-in, depth and weight",
            "orbital":    "orbital framing, subject centered, environmental context",
            "static":     "locked off composed framing, still contemplative",
        }
        mood_suffix   = _MOOD_TERMS.get(mood, "")
        camera_suffix = _CAMERA_TERMS.get(camera_style, "")

        # After pipeline_server merge, subject/scene already contain story brief data.
        # Use as-is — they are the complete anchors.
        char_anchor  = subject or nc_char
        scene_anchor = scene or nc_scene

        style_exclusion_negative, style_clause, char_anchor, scene_anchor, merged_raw = \
            self._resolve_style(raw_prompt, char_anchor, scene_anchor)

        steps        = cfg.get("steps",            35)
        cfgv         = cfg.get("cfg",              6.0)   # Juggernaut XL optimal range: 5–7
        # 1344×768 (16:9) avoids MPS INT_MAX overflow: 168×96 = 16,128 tokens → 8×16128²= 2.08B < INT_MAX.
        # 1024×1024 hits exactly 8×16384²= 2^31 and crashes Apple MPS every time.
        width        = int(cfg.get("width",        1344))
        height       = int(cfg.get("height",        768))
        seed         = self._resolve_seed(cfg)
        style_preset = cfg.get("style_preset",     "")
        output_mode  = cfg.get("output_mode",      "single")

        # Auto-expand sparse user prompt with framing, materials, quality tokens.
        # Skip compositional framing if a layout sketch ControlNet is active — the
        # sketch already encodes composition; adding framing text creates noise.
        layout_sketch_active = bool(data.get("layoutData", {}).get("sketchFile"))
        enhanced = self._enhance_concept_prompt(merged_raw, style_preset, output_mode,
                                                skip_framing=layout_sketch_active)

        # Textual Inversion / Embedding tokens prepended first (activate learned concepts)
        embed_tokens = cfg.get("embed_tokens", "").strip()

        # When a named style was translated (e.g. spider-verse → neutral terms), skip the
        # style_preset vocabulary prefix — those tokens drag in the named style's characters.
        # The aesthetic description is already in merged_raw via style_clause.
        has_named_style = bool(style_exclusion_negative)
        if has_named_style:
            prompt = enhanced
        elif style_preset and style_preset in self._STYLE_PRESETS:
            prompt = self._STYLE_PRESETS[style_preset] + " " + enhanced
        else:
            prompt = ("cinematic movie, hyperdetailed photography, " + enhanced) if enhanced else \
                     "cinematic movie, hyperdetailed photography, detailed concept art"

        # Append mood + camera conditioning from story brief
        extra = ", ".join(p for p in [mood_suffix, camera_suffix] if p)
        if extra:
            prompt = f"{prompt}, {extra}"

        # Embed tokens go at the very front (they need to be early in token sequence)
        if embed_tokens:
            prompt = f"{embed_tokens}, {prompt}"

        # Use style-specific negative unless the user supplied their own
        user_negative = cfg.get("negative_prompt", "").strip()
        negative = user_negative if user_negative else self._STYLE_NEGATIVES.get(style_preset, self._STYLE_NEGATIVES[""])
        # Character exclusions go at the FRONT of the negative (higher attention weight position)
        if style_exclusion_negative:
            negative = f"{style_exclusion_negative}, {negative}"

        # Character stylesheet: wider canvas, multi-view prompt prefix, white BG
        if output_mode == "stylesheet":
            width  = 1280
            height = 640
            prompt = (
                "character model sheet, multiple views, front view back view side view 3/4 view, "
                "turnaround reference sheet, white background, clean lines, "
                + prompt
            )
            negative = negative + ", cropped, close-up, single view, colored background"

        # ── LoRA stack — chain one or more LoRAs (nodes 300+) between checkpoint and
        # CLIP/sampler. Accepts a `loras` list [{name, strength, trigger}] (stackable)
        # and falls back to the legacy single lora_name/lora_strength/lora_trigger
        # fields. Each LoRA composes on the previous, so multiple trained looks
        # (character + style + detail) layer with independent strengths.
        lora_stack = []
        _raw_loras = cfg.get("loras")
        if isinstance(_raw_loras, list):
            for _it in _raw_loras:
                if isinstance(_it, dict) and str(_it.get("name", "")).strip():
                    lora_stack.append({
                        "name":     str(_it["name"]).strip(),
                        "strength": float(_it.get("strength", 0.75)),
                        "trigger":  str(_it.get("trigger", "")).strip(),
                    })
        if not lora_stack:
            _ln = cfg.get("lora_name", "").strip()
            if _ln:
                lora_stack.append({
                    "name":     _ln,
                    "strength": float(cfg.get("lora_strength", 0.75)),
                    "trigger":  cfg.get("lora_trigger", "").strip(),
                })
        lora_stack = lora_stack[:8]          # node-id budget 300–307
        use_lora   = bool(lora_stack)

        # Trigger words must land in the SUBJECT channel (text_g) to actually activate
        # each LoRA. They are prepended to text_g after it's built (below) — the raw
        # `prompt` does NOT reliably reach text_g in the char/scene path.
        _triggers = [l["trigger"] for l in lora_stack if l["trigger"]]

        # Negative embedding tokens (EasyNegative, bad_hands, etc.) prepend to negative
        neg_embed_tokens = cfg.get("neg_embed_tokens", "").strip()
        if neg_embed_tokens:
            negative = f"{neg_embed_tokens}, {negative}"

        # Scene-specific negative suppression based on extracted script cues.
        # POV shot: suppress the default "show the character from behind" tendency.
        # Group scene: suppress single-figure defaults.
        # Circular-room: suppress the fisheye/porthole/circular-frame misinterpretation.
        #
        # KEY RULE: if a layout sketch ControlNet is active, spatial info (count,
        # arrangement) is already encoded visually — adding it to text dilutes both.
        # Only inject count/arrangement text tokens when no sketch ControlNet is active.
        layout_sketch_active = bool(data.get("layoutData", {}).get("sketchFile"))

        if cfg.get("scene_is_pov"):
            negative = f"third person view, character from behind, rear shot, back of character, person walking away, tunnel perspective, fisheye lens, circular frame, {negative}"

        _group_n = cfg.get("scene_group_size", 0)
        if _group_n >= 2:
            _num_w = {2:"two",3:"three",4:"four",5:"five",6:"six",7:"seven",8:"eight",9:"nine",10:"ten"}
            n_word = _num_w.get(_group_n, str(_group_n))
            if not layout_sketch_active:
                # No sketch — inject strong numeric emphasis in both text channels
                count_phrase = (
                    f"({_group_n} people:1.4), ({_group_n} distinct figures:1.3), "
                    f"(exactly {_group_n} {n_word} people:1.3),"
                )
                prompt = f"{count_phrase} {prompt}"
            else:
                # Sketch already provides spatial ref — lighter text hint keeps model on-count
                count_phrase = f"({_group_n} people:1.2), ({_group_n} {n_word} figures:1.1),"
                prompt = f"{count_phrase} {prompt}"
            # Always suppress single-figure defaults when a group is specified
            negative = f"single person, solo, alone, one character, fewer than {_group_n}, {negative}"

        prompt_low = (cfg.get("prompt", "") + " " + cfg.get("scene", "")).lower()
        if any(w in prompt_low for w in ("circular room", "round room", "circular chamber", "cylindrical room", "rotunda")):
            negative = (
                "circular frame, circular border, fisheye lens, fisheye effect, porthole, "
                "circular window frame, round doorway, circular aperture, vignette circle, "
                "circular composition, circular crop, "
                + negative
            )

        # ── EVAL PATCH (removable) — auto-adjustments from previous iteration's eval ──
        eval_patch = cfg.get("_eval_patch") or data.get("_eval_patch")
        if eval_patch:
            if eval_patch.get("positive_suffix"):
                prompt   = f"{prompt}, {eval_patch['positive_suffix']}"
            if eval_patch.get("negative_suffix"):
                negative = f"{negative}, {eval_patch['negative_suffix']}"
        # ── END EVAL PATCH ────────────────────────────────────────────────────────

        _lora_last = str(300 + len(lora_stack) - 1) if use_lora else None
        model_ref  = [_lora_last, 0] if use_lora else ["1", 0]
        clip_ref   = [_lora_last, 1] if use_lora else ["1", 1]

        # CLIPTextEncodeSDXL channel separation:
        #   text_g → OpenCLIP-ViT-G: CHARACTER + SCENE only — visual identity, no style keywords
        #   text_l → CLIP-L:         STYLE + MOOD + CAMERA only — aesthetic category, no character
        #
        # This prevents named styles (e.g. "spider-verse") from overriding character identity.
        # Style words are high-frequency in training data and dominate text_g if mixed in —
        # isolating them to text_l keeps them as aesthetic guidance without crowding out the subject.

        # If Gemma 3 (Ollama) enriched the prompt, use its structured output directly —
        # it already applied channel separation rules and style isolation correctly.
        _llm = data.get("_llm_enriched")
        if _llm and _llm.get("text_g"):
            _quality_prefix = "cinematic movie, hyperdetailed photography, "
            text_g = f"{_quality_prefix}{_llm['text_g']}"
            if embed_tokens:
                text_g = f"{embed_tokens}, {text_g}"
            text_l = _llm.get("text_l") or "cinematic photography"
            if _llm.get("negative"):
                negative = f"{negative}, {_llm['negative']}"
        else:
            # text_g: character + scene, enhanced with quality/material cues. No style clause.
            _char_scene_raw = ", ".join(p for p in [char_anchor, scene_anchor] if p)
            if _char_scene_raw:
                _cs_enhanced = self._enhance_concept_prompt(
                    _char_scene_raw, style_preset, output_mode, skip_framing=layout_sketch_active
                )
                _count_prefix = ""
                if cfg.get("scene_group_size", 0) >= 2:
                    n = cfg["scene_group_size"]
                    _nw = {2:"two",3:"three",4:"four",5:"five",6:"six",7:"seven",8:"eight",9:"nine",10:"ten"}.get(n, str(n))
                    if not layout_sketch_active:
                        _count_prefix = f"({n} people:1.4), ({n} distinct figures:1.3), (exactly {n} {_nw} people:1.3), "
                    else:
                        _count_prefix = f"({n} people:1.2), ({n} {_nw} figures:1.1), "
                _quality_prefix = "cinematic movie, hyperdetailed photography, "
                text_g = f"{_count_prefix}{_quality_prefix}{_cs_enhanced}"
                if embed_tokens:
                    text_g = f"{embed_tokens}, {text_g}"
            else:
                text_g = prompt  # no character/scene: fall back to full prompt

            # text_l: style + mood + camera. No character detail.
            _style_tokens = style_clause if (style_clause and style_clause != raw_prompt) else \
                            (self._STYLE_PRESETS.get(style_preset, "").split(",")[0].strip() if style_preset else "")
            _text_l_parts = [p for p in [_style_tokens, mood_suffix, camera_suffix] if p]
            text_l = ", ".join(_text_l_parts) if _text_l_parts else _style_tokens or "cinematic photography"

        # ComfyUI's CLIPTextEncodeSDXL natively chunks a prompt into 77-token
        # windows and concatenates the conditioning, so a long prompt is encoded
        # IN FULL. Pre-truncating at one window (the old 380-char cap) silently
        # discarded the user's added detail — directly breaking the project's
        # "more input → more fidelity" contract. Keep only a generous runaway
        # guard (~4 CLIP windows), trimmed at a clause boundary so the leading
        # (highest-priority) tokens always survive.
        text_g = self._cap(text_g, max_chars=1500)
        text_l = self._cap(text_l, max_chars=1500)

        # LoRA trigger words go FIRST in the subject channel so each learned concept
        # activates before the rest of the description is read.
        if _triggers:
            text_g = f"{', '.join(_triggers)}, {text_g}"

        # Eval-retry corrections belong in the SUBJECT channel. Both the LLM path and
        # the char/scene path build text_g from anchors (not the raw `prompt` the patch
        # was appended to above), so without this the retry's positive emphasis would
        # never reach the encoder — the retry would feel like it "did nothing". Append
        # after the cap so the (weighted) corrective tokens are guaranteed to land.
        if eval_patch and eval_patch.get("positive_suffix"):
            text_g = f"{text_g}, {eval_patch['positive_suffix']}"

        def _clip_node(clip_ref, text_g, text_l, w, h):
            return {"class_type": "CLIPTextEncodeSDXL",
                    "inputs": {"clip": clip_ref,
                               "width": w, "height": h, "crop_w": 0, "crop_h": 0,
                               "target_width": w, "target_height": h,
                               "text_g": text_g, "text_l": text_l}}

        base = {
            "1": {"class_type": "CheckpointLoaderSimple",
                  "inputs":     {"ckpt_name": model}},
            "2": _clip_node(clip_ref, text_g,   text_l,   width, height),
            "3": _clip_node(clip_ref, negative, negative, width, height),
            "6": {"class_type": "VAEDecode",
                  "inputs":     {"samples": ["5", 0], "vae": ["1", 2]}},
            "7": {"class_type": "SaveImage",
                  "inputs":     {"filename_prefix": "pipeline_concept", "images": ["6", 0]}},
        }
        if use_lora:
            _prev_m, _prev_c = ["1", 0], ["1", 1]
            for _i, _l in enumerate(lora_stack):
                _nid = str(300 + _i)
                base[_nid] = {"class_type": "LoraLoader",
                              "inputs":     {"model": _prev_m, "clip": _prev_c,
                                             "lora_name": _l["name"],
                                             "strength_model": _l["strength"],
                                             "strength_clip":  _l["strength"]}}
                _prev_m, _prev_c = [_nid, 0], [_nid, 1]

        # Quality mode: "max" → DPM++ 3M SDE (sharper fine detail, better materials)
        #               "standard" → DPM++ 2M (faster, still excellent)
        quality_mode  = cfg.get("quality_mode", "standard")
        if quality_mode == "max":
            _sampler   = "dpmpp_3m_sde"
            _scheduler = "karras"
            _steps     = max(steps, 45)
        else:
            _sampler   = "dpmpp_2m"
            _scheduler = "karras"
            _steps     = steps

        ksampler_inputs = {
            "cfg": cfgv, "sampler_name": _sampler, "scheduler": _scheduler,
            "seed": seed, "steps": _steps,
            
            "model": model_ref, "positive": ["2", 0], "negative": ["3", 0],
        }

        # importFiles: multi-image array [{filename, strength}] from the multi-image field.
        # importFile: single-file fallback (first of importFiles, or legacy single upload).
        import_files = data.get("importFiles", [])
        ref_file     = data.get("importFile")
        if not import_files and ref_file:
            import_files = [{"filename": ref_file, "strength": 1.0}]
        ref_denoise = float(cfg.get("ref_denoise", 0.50))

        primary_ref = None  # image tensor reference used as blend base in multi-ref section
        layout_anchor = data.get("layoutAnchorFile")  # rough layout sketch → img2img base

        if import_files:
            blended = self._build_blend_chain(base, import_files, width, height, start_node=80)
            primary_ref = blended
            base["12"] = {"class_type": "VAEEncodeTiled",
                          "inputs":     {"pixels": blended, "vae": ["1", 2], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
            ksampler_inputs.update({"denoise": ref_denoise, "latent_image": ["12", 0]})
        elif img:
            # Upstream pipeline image (from a prior generation stage)
            base["10"] = {"class_type": "LoadImage",
                          "inputs":     {"image": self._img_path(img)}}
            base["11"] = {"class_type": "ImageScale",
                          "inputs":     {"image": ["10", 0], "upscale_method": "bilinear",
                                         "width": width, "height": height, "crop": "disabled"}}
            primary_ref = ["11", 0]
            base["12"] = {"class_type": "VAEEncodeTiled",
                          "inputs":     {"pixels": ["11", 0], "vae": ["1", 2], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
            ksampler_inputs.update({"denoise": 0.75, "latent_image": ["12", 0]})
        elif layout_anchor:
            # Layout sketch as img2img anchor — the "grey render → paint-over" step.
            # High denoise (0.82) means concept generates mostly fresh content while the
            # sketch provides loose structural signal. ControlNet from the same sketch adds
            # a second structural constraint so the composition doesn't drift.
            base["10"] = {"class_type": "LoadImage",
                          "inputs":     {"image": layout_anchor}}
            base["11"] = {"class_type": "ImageScale",
                          "inputs":     {"image": ["10", 0], "upscale_method": "bilinear",
                                         "width": width, "height": height, "crop": "disabled"}}
            primary_ref = ["11", 0]
            base["12"] = {"class_type": "VAEEncodeTiled",
                          "inputs":     {"pixels": ["11", 0], "vae": ["1", 2], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
            ksampler_inputs.update({"denoise": 0.82, "latent_image": ["12", 0]})
        else:
            base["4"] = {"class_type": "EmptyLatentImage",
                         "inputs":     {"batch_size": 1, "height": height, "width": width}}
            ksampler_inputs.update({"denoise": 1.0, "latent_image": ["4", 0]})

        # ── Reference image conditioning (nodes 40–59 IPAdapter, 40+ blend fallback) ──
        # IPAdapter encodes refs as CLIP vision embeddings injected into the model's
        # cross-attention — captures style/identity at a semantic level, not pixel level.
        # Falls back to pixel blending when IPAdapter isn't installed.
        ref_files_data    = data.get("refFiles", [])
        ipadapter_available = data.get("ipadapter_available", False)
        active_refs = [
            (r["filename"], float(r.get("strength", 0.5)))
            for r in ref_files_data if r.get("filename")
        ]

        if active_refs:
            if ipadapter_available:
                # IPAdapter path: each ref image → CLIP ViT-G encoder → attention injection
                ipa_mode   = cfg.get("ipa_mode", "style")
                ipa_preset = {
                    "identity": "PLUS FACE",
                    "face":     "PLUS FACE",
                    "style":    "PLUS (high strength)",
                    "color":    "PLUS (high strength)",
                    "balanced": "STANDARD (medium strength)",
                }.get(ipa_mode, "PLUS FACE" if style_preset == "realistic" else "PLUS (high strength)")
                # Chain from model_ref (the LoRA-stacked model) — NOT raw ["1",0] —
                # so a LoRA's UNet effect survives when reference images are used.
                base["90"] = {"class_type": "IPAdapterUnifiedLoader",
                              "inputs": {"model": model_ref, "preset": ipa_preset}}
                current_model = model_ref
                for idx, (fname, strength) in enumerate(active_refs[:6]):
                    load_id = str(40 + idx)
                    ipa_id  = str(50 + idx)
                    base[load_id] = {"class_type": "LoadImage", "inputs": {"image": fname}}
                    base[ipa_id]  = {
                        "class_type": "IPAdapterAdvanced",
                        "inputs": {
                            "model":          current_model,
                            "ipadapter":      ["90", 1],
                            "image":          [load_id, 0],
                            "weight":         min(strength * 0.8, 0.9),
                            "weight_type":    "linear",
                            "combine_embeds": "concat",
                            "start_at":       0.0,
                            "end_at":         1.0,
                            "embeds_scaling": "V only",
                            "image_negative": None,
                            "attn_mask":      None,
                        }
                    }
                    current_model = [ipa_id, 0]
                ksampler_inputs["model"] = current_model
            else:
                # Pixel-blend fallback when IPAdapter not installed
                n = [40]

                def _next():
                    nid = str(n[0]); n[0] += 1; return nid

                def _load_scale(filename):
                    lid = _next(); sid = _next()
                    base[lid] = {"class_type": "LoadImage", "inputs": {"image": filename}}
                    base[sid] = {"class_type": "ImageScale",
                                 "inputs": {"image": [lid, 0], "upscale_method": "lanczos",
                                            "width": width, "height": height, "crop": "center"}}
                    return [sid, 0]

                has_primary = primary_ref is not None
                if has_primary:
                    current = primary_ref
                    cumulative = 1.0
                    for fname, strength in active_refs:
                        ref_px = _load_scale(fname)
                        cumulative += strength
                        blend_f = strength / cumulative
                        bid = _next()
                        base[bid] = {"class_type": "ImageBlend",
                                     "inputs": {"image1": current, "image2": ref_px,
                                                "blend_factor": blend_f, "blend_mode": "normal"}}
                        current = [bid, 0]
                    enc_id = _next()
                    base[enc_id] = {"class_type": "VAEEncodeTiled",
                                    "inputs": {"pixels": current, "vae": ["1", 2],
                                               "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
                    ksampler_inputs["latent_image"] = [enc_id, 0]
                else:
                    first_file, first_str = active_refs[0]
                    current    = _load_scale(first_file)
                    cumulative = first_str
                    for fname, strength in active_refs[1:]:
                        ref_px = _load_scale(fname)
                        cumulative += strength
                        blend_f = strength / cumulative
                        bid = _next()
                        base[bid] = {"class_type": "ImageBlend",
                                     "inputs": {"image1": current, "image2": ref_px,
                                                "blend_factor": blend_f, "blend_mode": "normal"}}
                        current = [bid, 0]
                    enc_id = _next()
                    base[enc_id] = {"class_type": "VAEEncodeTiled",
                                    "inputs": {"pixels": current, "vae": ["1", 2],
                                               "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
                    base.pop("4", None)
                    ksampler_inputs.update({"denoise": ref_denoise, "latent_image": [enc_id, 0]})

        base["5"] = {"class_type": "KSampler", "inputs": ksampler_inputs}

        # ── Optional SDXL refiner pass ───────────────────────────────────────
        # Requires sd_xl_refiner_1.0.safetensors in models/checkpoints/
        if cfg.get("use_refiner") == "yes":
            refiner_steps = max(int(steps * 0.25), 5)  # ~25% of base steps
            base["30"] = {"class_type": "CheckpointLoaderSimple",
                          "inputs": {"ckpt_name": "sd_xl_refiner_1.0.safetensors"}}
            base["31"] = _clip_node(["30", 1], prompt,   text_l,   width, height)
            base["32"] = _clip_node(["30", 1], negative, negative, width, height)
            base["33"] = {"class_type": "VAEEncodeTiled",
                          "inputs": {"pixels": ["6", 0], "vae": ["30", 2],
                                     "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
            base["34"] = {"class_type": "KSampler",
                          "inputs": {
                              "model": ["30", 0], "positive": ["31", 0], "negative": ["32", 0],
                              "latent_image": ["33", 0],
                              "seed": seed,
                              "steps": refiner_steps, "cfg": cfgv,
                              "sampler_name": "dpmpp_2m", "scheduler": "karras",
                              "denoise": 0.25,
                          }}
            base["35"] = {"class_type": "VAEDecode",
                          "inputs": {"samples": ["34", 0], "vae": ["30", 2]}}
            # Redirect SaveImage to use the refined output
            base["7"]["inputs"]["images"] = ["35", 0]

        # ── Layout conditioning (ControlNet pose / depth / sketch) ──────────────
        layout = data.get("layoutData", {})
        if layout:
            _cn_boost  = float((cfg.get("_eval_patch") or data.get("_eval_patch") or {}).get("cn_strength_boost", 0.0))
            strength   = min(float(layout.get("cn_strength", 0.85)) + _cn_boost, 1.0)
            cn_id             = 20
            sdxl_cn           = data.get("sdxl_cn_models", {})
            sd15_cn           = data.get("sd15_cn_models", {})
            preprocessors_ok  = data.get("preprocessors_available", False)

            def _pick_cn(slot: str, fallback: str) -> str | None:
                """Return the best available ControlNet model name for a slot."""
                return sdxl_cn.get(slot) or sd15_cn.get(slot) or (fallback if sd15_cn else None)

            def _add_preprocessor(load_id: str, raw_ref: list, pp_class: str, pp_kwargs: dict) -> list:
                """Insert a preprocessor node if available; otherwise use raw image."""
                if preprocessors_ok:
                    base[str(cn_id + 1)] = {"class_type": pp_class,
                                             "inputs": {"image": raw_ref, **pp_kwargs}}
                    return [str(cn_id + 1), 0]
                return raw_ref  # bypass — raw image goes straight to ControlNet

            # Shot-type adds to prompt via CLIP; spatial control comes from ref files
            if layout.get("shot_type") and layout["shot_type"] not in ("medium", ""):
                shot_labels = {
                    "wide":          "wide establishing shot",
                    "close":         "close-up shot",
                    "over_shoulder": "over-the-shoulder shot",
                    "aerial":        "aerial bird's eye view shot",
                    "dutch":         "dutch angle shot",
                }
                extra = shot_labels.get(layout["shot_type"], "")
                if extra:
                    base["2"]["inputs"]["text_g"] = extra + ", " + base["2"]["inputs"]["text_g"]
                    base["2"]["inputs"]["text_l"] = extra + ", " + base["2"]["inputs"]["text_l"]

            # Pose file → (DWPreprocessor if available) → ControlNet openpose
            cn_model = _pick_cn("pose", "control_v11p_sd15_openpose.pth")
            if layout.get("poseFile") and cn_model:
                base[str(cn_id)] = {"class_type": "LoadImage", "inputs": {"image": layout["poseFile"]}}
                img_ref = _add_preprocessor(str(cn_id), [str(cn_id), 0], "DWPreprocessor",
                                            {"detect_hand": "enable", "detect_body": "enable",
                                             "detect_face": "enable", "resolution": 512})
                pp_offset = 1 if preprocessors_ok else 0
                base[str(cn_id + pp_offset + 1)] = {"class_type": "ControlNetLoader",
                                                     "inputs": {"control_net_name": cn_model}}
                base[str(cn_id + pp_offset + 2)] = {
                    "class_type": "ControlNetApplyAdvanced",
                    "inputs": {"control_net": [str(cn_id + pp_offset + 1), 0], "image": img_ref,
                               "positive": ["2", 0], "negative": ["3", 0],
                               # Ramp out at 70%: structural guidance early, diffusion breathes late
                               "strength": strength, "start_percent": 0.0, "end_percent": 0.7}}
                base["5"]["inputs"]["positive"] = [str(cn_id + pp_offset + 2), 0]
                base["5"]["inputs"]["negative"] = [str(cn_id + pp_offset + 2), 1]
                cn_id += pp_offset + 3

            # Depth file → (DepthAnythingPreprocessor if available) → ControlNet depth
            cn_model = _pick_cn("depth", "control_v11f1p_sd15_depth.pth")
            if layout.get("depthFile") and cn_model:
                prev_pos = base["5"]["inputs"].get("positive", ["2", 0])
                prev_neg = base["5"]["inputs"].get("negative", ["3", 0])
                base[str(cn_id)] = {"class_type": "LoadImage", "inputs": {"image": layout["depthFile"]}}
                img_ref = _add_preprocessor(str(cn_id), [str(cn_id), 0], "DepthAnythingPreprocessor",
                                            {"resolution": 512})
                pp_offset = 1 if preprocessors_ok else 0
                base[str(cn_id + pp_offset + 1)] = {"class_type": "ControlNetLoader",
                                                     "inputs": {"control_net_name": cn_model}}
                base[str(cn_id + pp_offset + 2)] = {
                    "class_type": "ControlNetApplyAdvanced",
                    "inputs": {"control_net": [str(cn_id + pp_offset + 1), 0], "image": img_ref,
                               "positive": prev_pos, "negative": prev_neg,
                               "strength": strength * 0.75, "start_percent": 0.0, "end_percent": 0.8}}
                base["5"]["inputs"]["positive"] = [str(cn_id + pp_offset + 2), 0]
                base["5"]["inputs"]["negative"] = [str(cn_id + pp_offset + 2), 1]
                cn_id += pp_offset + 3

            # Sketch file → (CannyEdgePreprocessor if available) → ControlNet canny
            cn_model = _pick_cn("canny", "control_v11p_sd15_canny.pth")
            if layout.get("sketchFile") and cn_model:
                prev_pos = base["5"]["inputs"].get("positive", ["2", 0])
                prev_neg = base["5"]["inputs"].get("negative", ["3", 0])
                base[str(cn_id)] = {"class_type": "LoadImage", "inputs": {"image": layout["sketchFile"]}}
                img_ref = _add_preprocessor(str(cn_id), [str(cn_id), 0], "CannyEdgePreprocessor",
                                            {"low_threshold": 100, "high_threshold": 200, "resolution": 512})
                pp_offset = 1 if preprocessors_ok else 0
                base[str(cn_id + pp_offset + 1)] = {"class_type": "ControlNetLoader",
                                                     "inputs": {"control_net_name": cn_model}}
                base[str(cn_id + pp_offset + 2)] = {
                    "class_type": "ControlNetApplyAdvanced",
                    "inputs": {"control_net": [str(cn_id + pp_offset + 1), 0], "image": img_ref,
                               "positive": prev_pos, "negative": prev_neg,
                               "strength": strength * 0.6, "start_percent": 0.0, "end_percent": 0.7}}
                base["5"]["inputs"]["positive"] = [str(cn_id + pp_offset + 2), 0]
                base["5"]["inputs"]["negative"] = [str(cn_id + pp_offset + 2), 1]

        # ── ControlNet from concept reference images ─────────────────────────
        # When the user uploads reference images for style/identity, also extract
        # structural depth from the primary ref so composition/spatial layout is
        # preserved alongside the style transfer (IP-Adapter handles "what it looks
        # like"; ControlNet handles "where things are").
        # Uses nodes 200+ to avoid collision with layout ControlNet (20–99).
        # Only fires when: a reference image is present AND depth CN model is available
        # AND ipa_mode is NOT identity/face (pure face lock needs no structure guide).
        ref_cn_source = (import_files[0]["filename"] if import_files else
                         (data.get("importFile") if data.get("importFile") else None))
        ipa_mode_check = cfg.get("ipa_mode", "style")
        sdxl_cn_ref   = data.get("sdxl_cn_models", {})
        sd15_cn_ref   = data.get("sd15_cn_models", {})
        preprocessors_ref = data.get("preprocessors_available", False)
        depth_cn_model = (sdxl_cn_ref.get("depth") or sd15_cn_ref.get("depth")
                          or ("control_v11f1p_sd15_depth.pth" if sd15_cn_ref else None))

        if (ref_cn_source and depth_cn_model
                and ipa_mode_check not in ("identity", "face")
                and (sdxl_cn_ref or sd15_cn_ref)):
            prev_pos = base["5"]["inputs"].get("positive", ["2", 0])
            prev_neg = base["5"]["inputs"].get("negative", ["3", 0])
            base["200"] = {"class_type": "LoadImage", "inputs": {"image": ref_cn_source}}
            ref_img_ref = ["200", 0]
            if preprocessors_ref:
                base["201"] = {"class_type": "DepthAnythingPreprocessor",
                               "inputs": {"image": ref_img_ref, "resolution": 512}}
                ref_img_ref = ["201", 0]
            base["202"] = {"class_type": "ControlNetLoader",
                           "inputs": {"control_net_name": depth_cn_model}}
            base["203"] = {
                "class_type": "ControlNetApplyAdvanced",
                "inputs": {"control_net": ["202", 0], "image": ref_img_ref,
                           "positive": prev_pos, "negative": prev_neg,
                           # User dial: how strongly the reference image's composition is
                           # enforced. Mild default so it guides without overriding IP-Adapter style.
                           "strength": float(cfg.get("ref_cn_strength", 0.35)),
                           "start_percent": 0.0, "end_percent": 0.7}}
            base["5"]["inputs"]["positive"] = ["203", 0]
            base["5"]["inputs"]["negative"] = ["203", 1]

        # ── Arrangement ControlNet (nodes 210–212) ────────────────────────────
        # Procedurally generated figure-layout image (circles/silhouettes) used as
        # a low-strength ControlNet hint for spatial composition guidance.
        # Prefer canny (responds to the silhouette outlines); fall back to depth.
        arrangement_file = data.get("arrangement_cn_file")
        if arrangement_file:
            sdxl_cn_arr   = data.get("sdxl_cn_models", {})
            sd15_cn_arr   = data.get("sd15_cn_models", {})
            canny_model   = (sdxl_cn_arr.get("canny") or sd15_cn_arr.get("canny")
                             or ("control_v11p_sd15_canny.pth" if sd15_cn_arr else None))
            arr_cn_model  = canny_model or (sdxl_cn_arr.get("depth") or sd15_cn_arr.get("depth"))
            if arr_cn_model:
                prev_pos = base["5"]["inputs"].get("positive", ["2", 0])
                prev_neg = base["5"]["inputs"].get("negative", ["3", 0])
                base["210"] = {"class_type": "LoadImage",
                               "inputs": {"image": arrangement_file}}
                base["211"] = {"class_type": "ControlNetLoader",
                               "inputs": {"control_net_name": arr_cn_model}}
                base["212"] = {
                    "class_type": "ControlNetApplyAdvanced",
                    "inputs": {
                        "control_net": ["211", 0], "image": ["210", 0],
                        "positive": prev_pos, "negative": prev_neg,
                        # Enforces the auto-generated figure arrangement. cfg-overridable
                        # (arrangement_cn_strength) though not surfaced as a primary UI dial.
                        "strength": float(cfg.get("arrangement_cn_strength", 0.45)),
                        "start_percent": 0.0, "end_percent": 0.65,
                    }}
                base["5"]["inputs"]["positive"] = ["212", 0]
                base["5"]["inputs"]["negative"] = ["212", 1]

        # ── Auto face + hand detail pass ─────────────────────────────────────
        # Detects faces/hands (even white or alpha placeholder areas) and runs a
        # targeted inpaint at denoise=0.30 so the model fills them with the same
        # style as the rest of the character. Requires ComfyUI-Impact-Pack +
        # face_yolov8n.pt / hand_yolov8n.pt in models/ultralytics/bbox/.
        if cfg.get("auto_detail", "yes") == "yes" and data.get("adetailer_available", False):
            current_img = base["7"]["inputs"]["images"]  # whatever SaveImage reads
            cur_pos = base["5"]["inputs"].get("positive", ["2", 0])
            cur_neg = base["5"]["inputs"].get("negative", ["3", 0])
            detail_steps   = max(int(steps * 0.5), 15)
            detail_cfg     = min(float(cfgv), 7.0)
            _face_detail = {
                "model": ["1", 0], "clip": ["1", 1], "vae": ["1", 2],
                "positive": cur_pos, "negative": cur_neg,
                "sam_model_opt": None, "segm_detector_opt": None,
                "seed": seed, "steps": detail_steps, "cfg": detail_cfg,
                "sampler_name": "dpmpp_2m", "scheduler": "karras",
                "feather": 5, "noise_mask": True, "force_inpaint": True,
                "bbox_threshold": 0.35, "bbox_dilation": 24, "bbox_crop_factor": 3.5,
                "guide_size": 512, "guide_size_for": True, "max_size": 1024,
                "sam_detection_hint": "center-1", "sam_dilation": 0, "sam_threshold": 0.93,
                "sam_bbox_expansion": 0, "sam_mask_hint_threshold": 0.7,
                "sam_mask_hint_use_negative": "False", "drop_size": 10, "refiner_ratio": 0.2,
            }
            # Face pass — denoise 0.30: sharpens features without drifting character identity
            # (0.45 was too aggressive and could change facial structure on unique characters)
            base["60"] = {"class_type": "UltralyticsDetectorProvider",
                          "inputs": {"model_name": "face_yolov8n.pt"}}
            base["61"] = {"class_type": "FaceDetailer",
                          "inputs": {**_face_detail, "image": current_img,
                                     "bbox_detector": ["60", 0], "denoise": 0.30}}
            # Hand pass — slightly lower denoise to preserve posed hand shapes
            base["62"] = {"class_type": "UltralyticsDetectorProvider",
                          "inputs": {"model_name": "hand_yolov8n.pt"}}
            base["63"] = {"class_type": "FaceDetailer",
                          "inputs": {**_face_detail, "image": ["61", 0],
                                     "bbox_detector": ["62", 0], "denoise": 0.38,
                                     "guide_size": 384, "max_size": 768}}
            base["7"]["inputs"]["images"] = ["63", 0]

        return base

    # ── Refine (face + anatomy fix — three backends depending on what's installed) ─

    def _refine(self, cfg, mode, data, img, mesh):
        if not img:
            return None
        method   = cfg.get("method",   "facerestore")
        targets  = cfg.get("targets",  "faces_hands")
        denoise  = float(cfg.get("denoise", 0.35))
        steps    = int(cfg.get("steps",     20))
        model    = cfg.get("model",    "v1-5-pruned-emaonly.safetensors")
        fr_model = cfg.get("fr_model", "GFPGANv1.4.pth")

        use_faces = targets in ("faces_hands", "faces")
        use_hands = targets in ("faces_hands", "hands")

        layout_anchor_sketch = data.get("layoutAnchorSketch") if data else None
        # Resolve ONCE and thread into every helper so a locked refine seed actually
        # makes the pass reproducible (same seed + same input = same refined image).
        seed = self._resolve_seed(cfg)
        # User dial: how tightly refine follows the concept's composition anchor.
        cn_strength = float(cfg.get("refine_cn_strength", 0.3))

        if method == "adetailer":
            return self._refine_adetailer(img, model, denoise, steps, use_faces, use_hands, seed)
        if method == "facerestore":
            return self._refine_facerestore(img, model, fr_model, denoise, steps, use_faces, use_hands, seed)
        # "img2img" — lowest common denominator, no custom nodes required
        return self._refine_img2img(img, model, denoise, steps, targets, layout_anchor_sketch, data, seed, cn_strength)

    def _refine_facerestore(self, img, model, fr_model, denoise, steps, use_faces, use_hands, seed=None):
        seed = self._seed() if seed is None else seed
        """FaceRestoreCFWithModel from comfyui-facerestore.
        Install: cd ComfyUI/custom_nodes && git clone https://github.com/ltdrdata/ComfyUI-facerestore
        Models (GFPGANv1.4.pth / codeformer.pth) go in ComfyUI/models/facerestore_models/
        """
        wf: dict = {
            "1": {"class_type": "LoadImage", "inputs": {"image": self._img_path(img)}},
        }
        current = ["1", 0]

        if use_faces:
            fidelity = 0.5 if "codeformer" in fr_model.lower() else 0.7
            wf["2"] = {"class_type": "FaceRestoreCFWithModel",
                       "inputs": {
                           "facerestore_model": fr_model,
                           "image":            current,
                           "facedetection":    "retinaface_resnet50",
                           "codeformer_fidelity": fidelity,
                       }}
            current = ["2", 0]

        # Hands have no restoration model — use a low-denoise img2img pass instead
        if use_hands:
            wf["10"] = {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": model}}
            wf["11"] = {"class_type": "CLIPTextEncode",
                        "inputs": {"clip": ["10", 1],
                                   "text": "correct hands, natural fingers, five fingers, detailed, sharp, high quality"}}
            wf["12"] = {"class_type": "CLIPTextEncode",
                        "inputs": {"clip": ["10", 1],
                                   "text": "extra fingers, mutated hands, deformed hands, fused fingers, missing fingers"}}
            wf["13"] = {"class_type": "VAEEncodeTiled",
                        "inputs": {"pixels": current, "vae": ["10", 2], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
            wf["14"] = {"class_type": "KSampler",
                        "inputs": {
                            "model": ["10", 0], "positive": ["11", 0], "negative": ["12", 0],
                            "latent_image": ["13", 0],
                            "seed": seed, "steps": steps, "cfg": 7.0,
                            "sampler_name": "euler", "scheduler": "normal",
                            "denoise": min(denoise, 0.3),
                        }}
            wf["15"] = {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["10", 2]}}
            current = ["15", 0]

        last = str(max(int(k) for k in wf) + 1)
        wf[last] = {"class_type": "SaveImage",
                    "inputs": {"filename_prefix": "pipeline_refine", "images": current}}
        return wf

    def _refine_adetailer(self, img, model, denoise, steps, use_faces, use_hands, seed=None):
        seed = self._seed() if seed is None else seed
        """Impact Pack: UltralyticsDetectorProvider + FaceDetailer.
        Install: ComfyUI-Impact-Pack. Models: face_yolov8n.pt, hand_yolov8n.pt
        in ComfyUI/models/ultralytics/bbox/
        """
        wf: dict = {
            "1":  {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": model}},
            "2":  {"class_type": "CLIPTextEncode",
                   "inputs": {"clip": ["1", 1], "text": "high quality, sharp, detailed, anatomically correct, natural"}},
            "3":  {"class_type": "CLIPTextEncode",
                   "inputs": {"clip": ["1", 1], "text": "deformed, distorted, blurry, ugly, extra fingers, mutated hands"}},
            "10": {"class_type": "LoadImage", "inputs": {"image": self._img_path(img)}},
        }
        current = ["10", 0]
        nid = 20
        detailer_base = {
            "model": ["1", 0], "clip": ["1", 1], "vae": ["1", 2],
            "positive": ["2", 0], "negative": ["3", 0],
            "sam_model_opt": None, "segm_detector_opt": None,
            "steps": steps, "cfg": 8.0,
            "sampler_name": "euler", "scheduler": "normal",
            "denoise": denoise, "feather": 5,
            "noise_mask": True, "force_inpaint": True,
            "bbox_threshold": 0.5, "bbox_dilation": 10, "bbox_crop_factor": 3.0,
            "guide_size": 256, "guide_size_for": True, "max_size": 768,
            "sam_detection_hint": "center-1", "sam_dilation": 0,
            "sam_threshold": 0.93, "sam_bbox_expansion": 0,
            "sam_mask_hint_threshold": 0.7, "sam_mask_hint_use_negative": "False",
            "drop_size": 10, "refiner_ratio": 0.2,
        }
        for detector_model in ([("face_yolov8n.pt", use_faces), ("hand_yolov8n.pt", use_hands)]):
            det_name, enabled = detector_model
            if not enabled:
                continue
            wf[str(nid)]   = {"class_type": "UltralyticsDetectorProvider",
                               "inputs": {"model_name": det_name}}
            wf[str(nid+1)] = {"class_type": "FaceDetailer",
                               "inputs": {**detailer_base, "image": current,
                                          "bbox_detector": [str(nid), 0], "seed": seed}}
            current = [str(nid+1), 0]
            nid += 2
        wf[str(nid)] = {"class_type": "SaveImage",
                        "inputs": {"filename_prefix": "pipeline_refine", "images": current}}
        return wf

    def _refine_img2img(self, img, model, denoise, steps, targets,
                         layout_anchor_sketch=None, data=None, seed=None, cn_strength=0.3):
        """Pure img2img refinement — no custom nodes required.
        Lower denoise preserves composition; uses a targeted prompt to push
        the model toward correct anatomy.
        """
        seed = self._seed() if seed is None else seed
        prompt_map = {
            "faces_hands": "correct anatomy, natural face, five fingers, sharp detail, high quality",
            "faces":       "natural face, correct facial features, sharp detail, high quality",
            "hands":       "correct hands, five fingers, natural fingers, sharp detail, high quality",
        }
        negative = "deformed, extra fingers, mutated hands, ugly face, blurry, low quality"
        wf = {
            "1":  {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": model}},
            "2":  {"class_type": "CLIPTextEncode",
                   "inputs": {"clip": ["1", 1], "text": prompt_map.get(targets, prompt_map["faces_hands"])}},
            "3":  {"class_type": "CLIPTextEncode",
                   "inputs": {"clip": ["1", 1], "text": negative}},
            "10": {"class_type": "LoadImage",      "inputs": {"image": self._img_path(img)}},
            "12": {"class_type": "VAEEncodeTiled", "inputs": {"pixels": ["10", 0], "vae": ["1", 2], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}},
            "5":  {"class_type": "KSampler",
                   "inputs": {
                       "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                       "latent_image": ["12", 0],
                       "seed": seed, "steps": steps, "cfg": 7.5,
                       "sampler_name": "euler", "scheduler": "normal",
                       "denoise": denoise,
                   }},
            "6":  {"class_type": "VAEDecode",  "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
            "7":  {"class_type": "SaveImage",
                   "inputs": {"filename_prefix": "pipeline_refine", "images": ["6", 0]}},
        }

        # Layout sketch ControlNet — light structural anchor (0.3 strength) to prevent
        # composition drift during the refine img2img pass. Only fires if CN models present.
        if layout_anchor_sketch and data and data.get("controlnet_available"):
            sdxl_cn = data.get("sdxl_cn_models", {})
            sd15_cn = data.get("sd15_cn_models", {})
            canny_cn = sdxl_cn.get("canny") or sd15_cn.get("canny")
            if canny_cn:
                preprocessors_ok = data.get("preprocessors_available", False)
                wf["20"] = {"class_type": "LoadImage", "inputs": {"image": layout_anchor_sketch}}
                img_ref = ["20", 0]
                if preprocessors_ok:
                    wf["21"] = {"class_type": "CannyEdgePreprocessor",
                                "inputs": {"image": img_ref, "low_threshold": 100,
                                           "high_threshold": 200, "resolution": 512}}
                    img_ref = ["21", 0]
                    cn_loader_id, cn_apply_id = "22", "23"
                else:
                    cn_loader_id, cn_apply_id = "21", "22"
                wf[cn_loader_id] = {"class_type": "ControlNetLoader",
                                    "inputs": {"control_net_name": canny_cn}}
                wf[cn_apply_id] = {
                    "class_type": "ControlNetApplyAdvanced",
                    "inputs": {
                        "control_net": [cn_loader_id, 0], "image": img_ref,
                        "positive": ["2", 0], "negative": ["3", 0],
                        "strength": cn_strength, "start_percent": 0.0, "end_percent": 0.6,
                    }}
                wf["5"]["inputs"]["positive"] = [cn_apply_id, 0]
                wf["5"]["inputs"]["negative"] = [cn_apply_id, 1]

        return wf

    # ── Previs (AnimateDiff) ──────────────────────────────────────────────────

    def _previs(self, cfg, mode, data, img, mesh):
        model    = cfg.get("model",   "v1-5-pruned.ckpt")
        ad_model = cfg.get("ad_model","mm_sd_v15_v2.ckpt")
        prompt   = cfg.get("prompt",  "smooth camera movement, cinematic")
        frames   = int(cfg.get("frames", 16))
        fps      = cfg.get("fps",     8)
        steps    = int(cfg.get("steps",   20))
        seed     = self._resolve_seed(cfg)

        wf: dict = {
            "1":  {"class_type": "CheckpointLoaderSimple",
                   "inputs":     {"ckpt_name": model}},
            "2":  {"class_type": "CLIPTextEncode",
                   "inputs":     {"clip": ["1", 1], "text": prompt}},
            "3":  {"class_type": "CLIPTextEncode",
                   "inputs":     {"clip": ["1", 1], "text": "watermark, text, blurry, still"}},
            "5":  {"class_type": "ADE_AnimateDiffLoaderWithContext",
                   "inputs":     {
                       "model":          ["1", 0],
                       "model_name":     ad_model,
                       "beta_schedule":  "sqrt_linear (AnimateDiff)",
                   }},
            "6":  {"class_type": "KSampler",
                   "inputs":     {
                       "cfg": 7.0, "seed": seed, "steps": steps,
                       "sampler_name": "euler", "scheduler": "normal",
                       "model": ["5", 0], "positive": ["2", 0], "negative": ["3", 0],
                   }},
            "7":  {"class_type": "VAEDecode",
                   "inputs":     {"samples": ["6", 0], "vae": ["1", 2]}},
            "8":  {"class_type": "SaveAnimatedWEBP",
                   "inputs":     {"filename_prefix": "pipeline_previs",
                                  "images": ["7", 0], "fps": fps, "lossless": False, "quality": 85,
                                  "method": "default"}},
        }

        if img:
            # Use upstream concept as start frame — motion module animates from it
            wf["10"] = {"class_type": "LoadImage",
                        "inputs":     {"image": self._img_path(img)}}
            wf["11"] = {"class_type": "ImageScale",
                        "inputs":     {"image": ["10", 0], "upscale_method": "lanczos",
                                       "width": 512, "height": 512, "crop": "center"}}
            wf["12"] = {"class_type": "VAEEncodeTiled",
                        "inputs":     {"pixels": ["11", 0], "vae": ["1", 2],
                                       "tile_size": 512, "overlap": 64,
                                       "temporal_size": 64, "temporal_overlap": 8}}
            wf["13"] = {"class_type": "RepeatLatentBatch",
                        "inputs":     {"samples": ["12", 0], "amount": frames}}
            wf["6"]["inputs"]["latent_image"] = ["13", 0]
            wf["6"]["inputs"]["denoise"] = 0.75
        else:
            wf["4"] = {"class_type": "EmptyLatentImage",
                       "inputs":     {"batch_size": frames, "height": 512, "width": 512}}
            wf["6"]["inputs"]["latent_image"] = ["4", 0]
            wf["6"]["inputs"]["denoise"] = 1.0

        return wf

    # ── 3D Mesh ───────────────────────────────────────────────────────────────

    def _mesh(self, cfg, mode, data, img, mesh):
        if not img:
            return None
        method = cfg.get("method", "triposr")
        if method == "hunyuan3d":
            return self._mesh_hunyuan3d(cfg, img)
        if method == "comfy3d":
            return self._mesh_comfy3d(cfg, img)
        return self._mesh_triposr(cfg, img)

    def _mesh_triposr(self, cfg, img):
        """TripoSR — fast single-image 3D. MPS/CPU/CUDA. Nodes: ComfyUI-Flowty-TripoSR."""
        resolution = int(cfg.get("resolution", 256))
        threshold  = float(cfg.get("threshold", 25.0))
        return {
            "1": {"class_type": "LoadImage",
                  "inputs": {"image": self._img_path(img)}},
            "2": {"class_type": "TripoSRModelLoader",
                  "inputs": {"model": "stabilityai/TripoSR", "chunk_size": 8192}},
            "3": {"class_type": "TripoSRSampler",
                  "inputs": {
                      "image":                ["1", 0],
                      "model":                ["2", 0],
                      "geometry_resolution":  resolution,
                      "threshold":            threshold,
                      "do_remove_background": True,
                      "foreground_ratio":     0.85,
                  }},
            "4": {"class_type": "TripoSRViewer",
                  "inputs": {"mesh": ["3", 0], "filename_prefix": "pipeline_mesh/mesh"}},
        }

    def _mesh_hunyuan3d(self, cfg, img):
        """Hunyuan3D — high-quality multi-view 3D. MPS/CPU/CUDA. Nodes: Comfyui_Hunyuan3D_EX."""
        steps    = int(cfg.get("steps", 50))
        guidance = float(cfg.get("guidance_scale", 7.5))
        seed     = self._resolve_seed(cfg)
        return {
            "1": {"class_type": "LoadImage",
                  "inputs": {"image": self._img_path(img)}},
            "2": {"class_type": "SquareImage",
                  "inputs": {"image": ["1", 0], "background": "white"}},
            "3": {"class_type": "Hunyuan3DNode",
                  "inputs": {
                      "image":           ["2", 0],
                      "steps":           steps,
                      "guidance_scale":  guidance,
                      "seed":            seed,
                      "octree_resolution": 256,
                  }},
            "4": {"class_type": "TriMeshViewer",
                  "inputs": {"mesh": ["3", 0], "filename_prefix": "pipeline_mesh/mesh"}},
        }

    def _mesh_comfy3d(self, cfg, img):
        """Comfy3D/TRELLIS — CUDA only. Nodes: ComfyUI-3D-Pack."""
        steps    = cfg.get("steps", 50)
        guidance = cfg.get("guidance_scale", 7.5)
        seed     = self._resolve_seed(cfg)
        return {
            "1": {"class_type": "LoadImage",
                  "inputs": {"image": self._img_path(img)}},
            "2": {"class_type": "[Comfy3D] Load Trellis Structured 3D Latents Models",
                  "inputs": {"model_name": "jetx/TRELLIS-image-large"}},
            "3": {"class_type": "[Comfy3D] Trellis Structured 3D Latents Models",
                  "inputs": {
                      "trellis_pipe":    ["2", 0],
                      "reference_image": ["1", 0],
                      "seed":            seed,
                      
                      "guidance_scale":  float(guidance),
                      "sparse_steps":    int(steps),
                      "sparse_cfg":      3,
                      "slat_steps":      int(steps),
                  }},
            "4": {"class_type": "[Comfy3D] Save 3D Mesh",
                  "inputs": {"mesh": ["3", 0], "filename_prefix": "pipeline_mesh/mesh_0"}},
        }

    # ── Texture ───────────────────────────────────────────────────────────────

    def _texture(self, cfg, mode, data, img, mesh):
        """Generate a diffuse texture map from the upstream concept image.

        Runs SDXL img2img + IPAdapter at 896×896 (MPS-safe: 12544 tokens, 1.26B < INT_MAX),
        then scales to the requested texture resolution (default 1024×1024). The output
        can be projected/baked onto the mesh in any DCC tool.

        Zone files are loaded as additional IPAdapter references for front/back/detail views.
        """
        if not img:
            return None

        prompt    = cfg.get("prompt",  "flat diffuse texture map, even lighting, no shadows, frontal view, clean surface")
        steps     = int(cfg.get("steps",   30))
        seed      = self._resolve_seed(cfg)
        tex_res   = int(cfg.get("resolution", 1024))
        denoise   = float(cfg.get("denoise", 0.35))
        model     = cfg.get("model",   "Juggernaut-XL_v9.safetensors")
        primary   = data.get("directionFile")   # "Your Material Reference"
        zone1     = data.get("zone1File")
        zone2     = data.get("zone2File")
        zone3     = data.get("zone3File")
        ipadapter_available = data.get("ipadapter_available", False)

        # Diffusion at 896×896 (MPS-safe), scale to tex_res afterward
        diff_size = 896
        negative  = "shadows, dramatic lighting, reflections, specular, background, bokeh, blurry"

        wf: dict = {
            "1":  {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": model}},
            "2":  {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": prompt}},
            "3":  {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": negative}},
            "10": {"class_type": "LoadImage",   "inputs": {"image": self._img_path(img)}},
            "11": {"class_type": "ImageScale",  "inputs": {"image": ["10", 0], "upscale_method": "lanczos",
                                                             "width": diff_size, "height": diff_size, "crop": "center"}},
            "12": {"class_type": "VAEEncodeTiled", "inputs": {"pixels": ["11", 0], "vae": ["1", 2],
                                                               "tile_size": 512, "overlap": 64,
                                                               "temporal_size": 64, "temporal_overlap": 8}},
            "5":  {"class_type": "KSampler", "inputs": {
                "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                "latent_image": ["12", 0], "seed": seed,
                "steps": steps, "cfg": 5.0,
                "sampler_name": "dpmpp_2m", "scheduler": "karras", "denoise": denoise,
            }},
            "6":  {"class_type": "VAEDecode",  "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
            # Scale to requested texture resolution after diffusion
            "7":  {"class_type": "ImageScale", "inputs": {"image": ["6", 0], "upscale_method": "lanczos",
                                                            "width": tex_res, "height": tex_res, "crop": "center"}},
            "8":  {"class_type": "SaveImage",  "inputs": {"filename_prefix": "pipeline_texture", "images": ["7", 0]}},
        }

        # IPAdapter: concept image + user material/zone refs as visual identity anchors
        if ipadapter_available:
            ref_images = [self._img_path(img)]
            if primary: ref_images.append(primary)
            if zone1:   ref_images.append(zone1)
            if zone2:   ref_images.append(zone2)
            if zone3:   ref_images.append(zone3)

            wf["90"] = {"class_type": "IPAdapterUnifiedLoader",
                        "inputs": {"model": ["1", 0], "preset": "PLUS (high strength)"}}
            current_model = ["1", 0]
            for idx, ref in enumerate(ref_images[:4]):
                lid = str(40 + idx)
                aid = str(50 + idx)
                wf[lid] = {"class_type": "LoadImage", "inputs": {"image": ref}}
                wf[aid] = {"class_type": "IPAdapterAdvanced",
                            "inputs": {
                                "model": current_model, "ipadapter": ["90", 1],
                                "image": [lid, 0],
                                "weight": 0.65, "weight_type": "linear",
                                "combine_embeds": "concat", "start_at": 0.0, "end_at": 1.0,
                                "embeds_scaling": "V only", "image_negative": None, "attn_mask": None,
                            }}
                current_model = [aid, 0]
            wf["5"]["inputs"]["model"] = current_model

        return wf

    # ── Lighting (IC-Light) ───────────────────────────────────────────────────

    # Maps the UI light_dir value → (prompt addition, negative hint)
    _LIGHT_PROMPTS = {
        "natural":     ("natural soft lighting, diffused daylight, realistic shadows", "harsh light, overexposed"),
        "dramatic":    ("dramatic side lighting, hard shadows, chiaroscuro, strong contrast", "flat lighting, overexposed"),
        "golden_hour": ("golden hour sunlight, warm orange tones, long soft shadows", "cold light, harsh shadows"),
        "night":       ("night scene, moonlit, cool blue ambient, subtle artificial light", "daylight, overexposed"),
        "studio":      ("studio three-point lighting, clean even illumination, soft shadows", "outdoor light, harsh shadows"),
        "backlit":     ("backlit subject, rim lighting, glowing edges, silhouette halo", "flat lighting, front lit"),
        "overcast":    ("overcast sky, flat diffused light, low contrast, soft fill", "hard shadows, strong highlights"),
        "neon":        ("neon lighting, vibrant colored lights, urban night, glow", "natural lighting, daylight"),
    }

    def _lighting(self, cfg, mode, data, img, mesh):
        if not img:
            return None

        method    = cfg.get("method",    "img2img")
        light_dir = cfg.get("light_dir", "natural")
        steps     = int(cfg.get("steps",    25))
        cfgv      = float(cfg.get("cfg",    5.0))
        denoise   = float(cfg.get("denoise", 0.20))
        seed      = self._resolve_seed(cfg)
        model     = cfg.get("model",    "Juggernaut-XL_v9.safetensors")
        bg_file   = data.get("directionFile")

        if method == "iclight":
            # Prefer user-specified checkpoint; fall back to first available SD1.5 model or the canonical name
            available = data.get("available_checkpoints", [])
            sd15_candidates = [m for m in available if "v1-5" in m or "sd15" in m.lower() or "1.5" in m]
            sd15_model = cfg.get("sd15_model") or (sd15_candidates[0] if sd15_candidates else "v1-5-pruned-emaonly.safetensors")
            return self._lighting_iclight(img, bg_file, light_dir, steps, cfgv, denoise, seed,
                                          cfg.get("iclight_model", "ic-light-fbc.safetensors"),
                                          sd15_model=sd15_model)

        # ── Default: SDXL img2img with lighting-aware prompt ─────────────────
        light_prompt, light_neg = self._LIGHT_PROMPTS.get(
            light_dir, self._LIGHT_PROMPTS["natural"]
        )
        base_prompt = cfg.get("prompt", "cinematic still, photorealistic")
        pos_text    = f"{base_prompt}, {light_prompt}"
        neg_text    = f"low quality, blurry, {light_neg}"

        return {
            "1": {"class_type": "CheckpointLoaderSimple",
                  "inputs": {"ckpt_name": model}},
            "2": {"class_type": "LoadImage",
                  "inputs": {"image": self._img_path(img)}},
            "20": {"class_type": "ImageScale",
                   "inputs": {"image": ["2", 0], "upscale_method": "bilinear",
                              "width": 1344, "height": 768, "crop": "disabled"}},
            "3": {"class_type": "VAEEncodeTiled",
                  "inputs": {"pixels": ["20", 0], "vae": ["1", 2], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}},
            "4": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": pos_text, "clip": ["1", 1]}},
            "5": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": neg_text,  "clip": ["1", 1]}},
            "6": {"class_type": "KSampler",
                  "inputs": {
                      "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0],
                      "latent_image": ["3", 0],
                      "seed": seed, 
                      "steps": steps, "cfg": cfgv,
                      "sampler_name": "dpmpp_2m", "scheduler": "karras",
                      "denoise": denoise,
                  }},
            "7": {"class_type": "VAEDecode",
                  "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
            "8": {"class_type": "SaveImage",
                  "inputs": {"filename_prefix": "pipeline_light", "images": ["7", 0]}},
        }

    def _lighting_iclight(self, img, bg_file, light_dir, steps, cfgv, denoise, seed, iclight_model, sd15_model="v1-5-pruned-emaonly.safetensors"):
        """IC-Light relighting — requires SD1.5 checkpoint + IC-Light unet in models/unet/."""
        light_prompt, light_neg = self._LIGHT_PROMPTS.get(light_dir, self._LIGHT_PROMPTS["natural"])

        # LightSource position strings match LightPosition enum values
        _pos_map = {
            "natural": "Top Light", "dramatic": "Left Light",
            "golden_hour": "Top Right Light", "night": "Top Light",
            "studio": "Top Light", "backlit": "Bottom Light",
            "overcast": "Top Light", "neon": "Left Light",
        }
        light_pos = _pos_map.get(light_dir, "Top Light")

        wf = {
            "1": {"class_type": "CheckpointLoaderSimple",
                  "inputs": {"ckpt_name": sd15_model}},
            "2": {"class_type": "LoadImage",
                  "inputs": {"image": self._img_path(img)}},
            "20": {"class_type": "ImageScale",
                   "inputs": {"image": ["2", 0], "upscale_method": "bilinear",
                              "width": 512, "height": 512, "crop": "disabled"}},
            "3": {"class_type": "VAEEncodeTiled",
                  "inputs": {"pixels": ["20", 0], "vae": ["1", 2], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}},
            "4": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": light_prompt, "clip": ["1", 1]}},
            "5": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": light_neg, "clip": ["1", 1]}},
            "6": {"class_type": "LightSource",
                  "inputs": {
                      "light_position": light_pos, "multiplier": 1.0,
                      "start_color": "#FFFFFF", "end_color": "#000000",
                      "width": 512, "height": 512,
                  }},
            "7": {"class_type": "VAEEncodeTiled",
                  "inputs": {"pixels": ["6", 0], "vae": ["1", 2], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}},
            "8": {"class_type": "LoadAndApplyICLightUnet",
                  "inputs": {"model": ["1", 0], "model_path": iclight_model}},
            "9": {"class_type": "ICLightConditioning",
                  "inputs": {
                      "positive": ["4", 0], "negative": ["5", 0],
                      "vae": ["1", 2], "foreground": ["3", 0],
                      "multiplier": 0.18215, "opt_background": ["7", 0],
                  }},
            "10": {"class_type": "KSampler",
                   "inputs": {
                       "model": ["8", 0], "positive": ["9", 0], "negative": ["9", 1],
                       "latent_image": ["9", 2],
                       "seed": seed, 
                       "steps": steps, "cfg": cfgv,
                       "sampler_name": "dpmpp_2m", "scheduler": "karras",
                       "denoise": denoise,
                   }},
            "11": {"class_type": "VAEDecode",
                   "inputs": {"samples": ["10", 0], "vae": ["1", 2]}},
            "12": {"class_type": "SaveImage",
                   "inputs": {"filename_prefix": "pipeline_light", "images": ["11", 0]}},
        }

        if bg_file:
            wf["13"] = {"class_type": "LoadImage",      "inputs": {"image": bg_file}}
            wf["21"] = {"class_type": "ImageScale",     "inputs": {"image": ["13", 0], "upscale_method": "bilinear",
                                                                    "width": 512, "height": 512, "crop": "disabled"}}
            wf["14"] = {"class_type": "VAEEncodeTiled", "inputs": {"pixels": ["21", 0], "vae": ["1", 2], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
            wf["9"]["inputs"]["opt_background"] = ["14", 0]

        return wf

    # ── Render (upscale + optional detail pass) ───────────────────────────────

    def _render(self, cfg, mode, data, img, mesh):
        if not img:
            # No upstream image — if we have a narrative_context or prompt, generate
            # directly at full resolution (single-pass concept + detail).
            nc         = data.get("narrative_context", {})
            raw_prompt = cfg.get("prompt", "").strip()
            subject    = nc.get("character", "") or cfg.get("subject", "")
            scene      = nc.get("scene", "")     or cfg.get("scene", "")
            if not (subject or scene or raw_prompt):
                return None
            vision = ", ".join(p for p in [subject, scene, raw_prompt] if p)
            style  = cfg.get("style_preset", "")
            style_prefix = self._STYLE_PRESETS.get(style, "cinematic movie, hyperdetailed photography,")
            prompt   = f"{style_prefix} {vision}, highly detailed, sharp focus, 8k resolution, masterpiece"
            negative = self._STYLE_NEGATIVES.get(style, self._STYLE_NEGATIVES[""])
            ckpt     = cfg.get("checkpoint", "Juggernaut-XL_v9.safetensors")
            scale    = int(cfg.get("scale", 2))
            width    = {2: 2048, 4: 4096}.get(scale, 2048)
            height   = int(width * 9 / 16)  # 16:9 default
            seed     = self._resolve_seed(cfg)
            return {
                "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
                "2": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": prompt}},
                "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": negative}},
                "4": {"class_type": "EmptyLatentImage",
                      "inputs": {"width": min(width, 2048), "height": min(height, 1152), "batch_size": 1}},
                "5": {"class_type": "KSampler",
                      "inputs": {
                          "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                          "latent_image": ["4", 0],
                          "seed": seed, "steps": int(cfg.get("steps", 30)),
                          "cfg": 6.0, "sampler_name": "dpmpp_2m", "scheduler": "karras",
                          "denoise": 1.0, 
                      }},
                "6": {"class_type": "VAEDecode",  "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
                "7": {"class_type": "SaveImage",  "inputs": {"filename_prefix": "pipeline_render", "images": ["6", 0]}},
            }

        method    = cfg.get("render_method", "hires_fix")
        scale     = int(cfg.get("scale", 2))
        width_map = {2: 2048, 4: 4096}
        out_width = width_map.get(scale, 2048)

        # ── ESRGAN: AI texture upscaling ───────────────────────────────────
        esrgan_model = cfg.get("upscaler") or ""
        if method == "esrgan" or esrgan_model:
            if not esrgan_model:
                esrgan_model = "RealESRGAN_x4plus.pth"
            return {
                "1": {"class_type": "LoadImage",
                      "inputs": {"image": self._img_path(img)}},
                "2": {"class_type": "UpscaleModelLoader",
                      "inputs": {"model_name": esrgan_model}},
                "3": {"class_type": "ImageUpscaleWithModel",
                      "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]}},
                "4": {"class_type": "SaveImage",
                      "inputs": {"filename_prefix": "pipeline_render", "images": ["3", 0]}},
            }

        # ── Simple resize: lanczos — artifact-free, no AI ──────────────────
        if method == "resize":
            return {
                "1": {"class_type": "LoadImage",
                      "inputs": {"image": self._img_path(img)}},
                "2": {"class_type": "ImageScale",
                      "inputs": {"image": ["1", 0], "upscale_method": "lanczos",
                                 "width": out_width, "height": 0, "crop": "disabled"}},
                "3": {"class_type": "SaveImage",
                      "inputs": {"filename_prefix": "pipeline_render", "images": ["2", 0]}},
            }

        # ── Hires Fix: upscale → diffusion detail pass ─────────────────────
        # Upscales the image first, then runs KSampler at low denoise to bake in
        # fine detail that wasn't visible at the lower generation resolution.
        ckpt    = cfg.get("checkpoint", "Juggernaut-XL_v9.safetensors")
        denoise = float(cfg.get("hires_denoise", 0.30))
        steps   = int(cfg.get("steps", 20))
        seed    = self._resolve_seed(cfg)
        _default_pos = "masterpiece, best quality, highly detailed, sharp focus, 8k resolution"
        pos_prompt = cfg.get("prompt", _default_pos) or _default_pos
        neg_prompt = cfg.get("negative_prompt", "blurry, low quality, noise, grain, watermark, text, jpeg artifacts, low res")

        # SD1.5 applies self-attention at full latent resolution — at 2048 that is
        # 256×(h/8) tokens which overflows MPS INT_MAX.  Cap at 1024 wide for SD1.5.
        # SDXL applies attention at latent/2, so 2048 is safe (9 216 tokens per head).
        _ckpt_lower = ckpt.lower()
        _is_sdxl = any(k in _ckpt_lower for k in ("xl", "sdxl", "juggernaut", "realvis", "playground"))
        if not _is_sdxl and out_width > 1024:
            out_width = 1024

        base = {
            "1":  {"class_type": "CheckpointLoaderSimple",
                   "inputs": {"ckpt_name": ckpt}},
            "2":  {"class_type": "CLIPTextEncode",
                   "inputs": {"clip": ["1", 1], "text": pos_prompt}},
            "3":  {"class_type": "CLIPTextEncode",
                   "inputs": {"clip": ["1", 1], "text": neg_prompt}},
            "10": {"class_type": "LoadImage",
                   "inputs": {"image": self._img_path(img)}},
            "11": {"class_type": "ImageScale",
                   "inputs": {"image": ["10", 0], "upscale_method": "lanczos",
                              "width": out_width, "height": 0, "crop": "disabled"}},
            "12": {"class_type": "VAEEncodeTiled",
                   "inputs": {"pixels": ["11", 0], "vae": ["1", 2],
                              "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}},
            "5":  {"class_type": "KSampler",
                   "inputs": {
                       "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                       "latent_image": ["12", 0],
                       "seed": seed, 
                       "steps": steps, "cfg": 5.0,
                       "sampler_name": "dpmpp_2m", "scheduler": "karras",
                       "denoise": denoise,
                   }},
            "6":  {"class_type": "VAEDecode",
                   "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
            "7":  {"class_type": "SaveImage",
                   "inputs": {"filename_prefix": "pipeline_render", "images": ["6", 0]}},
        }

        # ── IPAdapter: inject reference embeddings when user supplies style refs ─
        # Reference images attached to render drive visual identity at the detail pass,
        # preventing character/style drift from the original concept.
        ipadapter_available = data.get("ipadapter_available", False)
        import_files = data.get("importFiles", [])
        active_refs  = [(f["filename"], float(f.get("strength", 1.0)))
                        for f in import_files if f.get("filename")] if import_files else []
        if ipadapter_available and active_refs:
            style_preset = cfg.get("style_preset", "")
            ipa_preset   = "PLUS FACE" if style_preset == "realistic" else "PLUS (high strength)"
            base["90"] = {"class_type": "IPAdapterUnifiedLoader",
                          "inputs": {"model": ["1", 0], "preset": ipa_preset}}
            current_model = ["1", 0]
            for idx, (fname, strength) in enumerate(active_refs[:4]):
                load_id = str(40 + idx)
                ipa_id  = str(50 + idx)
                base[load_id] = {"class_type": "LoadImage", "inputs": {"image": fname}}
                base[ipa_id]  = {
                    "class_type": "IPAdapterAdvanced",
                    "inputs": {
                        "model": current_model, "ipadapter": ["90", 1],
                        "image": [load_id, 0],
                        "weight": min(strength * 0.6, 0.75), "weight_type": "linear",
                        "combine_embeds": "concat", "start_at": 0.0, "end_at": 1.0,
                        "embeds_scaling": "V only", "image_negative": None, "attn_mask": None,
                    }
                }
                current_model = [ipa_id, 0]
            base["5"]["inputs"]["model"] = current_model

        return base

    # ── Composite (ControlNet / img2img) ──────────────────────────────────────

    def _composite(self, cfg, mode, data, img, mesh):
        """Place any element onto the scene — characters, props, VFX sims, whatever."""
        if not img:
            return None

        # Accept element from zone1 (character/prop) or vfxFile (sim render) — same logic
        element_file = data.get("zone1File") or data.get("vfxFile")
        if not element_file:
            return None

        method     = cfg.get("method",     "harmonize")
        blend_mode = cfg.get("blend_mode", "normal")
        opacity    = float(cfg.get("opacity", 1.0))
        denoise    = float(cfg.get("denoise", 0.25))
        model      = cfg.get("model",      "Juggernaut-XL_v9.safetensors")
        prompt     = cfg.get("prompt",     "matching lighting, same art style, seamless composite")
        steps      = int(cfg.get("steps",  20))
        cfgv       = float(cfg.get("cfg",  5.0))
        seed       = self._resolve_seed(cfg)

        wf: dict = {
            "1": {"class_type": "LoadImage",
                  "inputs": {"image": self._img_path(img)}},
            "2": {"class_type": "LoadImage",
                  "inputs": {"image": element_file}},
            "3": {"class_type": "ImageScale",
                  "inputs": {"image": ["2", 0], "upscale_method": "bilinear",
                             "width": 0, "height": 0, "crop": "disabled"}},
            "4": {"class_type": "ImageBlend",
                  "inputs": {"image1": ["1", 0], "image2": ["3", 0],
                             "blend_factor": opacity, "blend_mode": blend_mode}},
        }

        if method == "blend":
            wf["5"] = {"class_type": "SaveImage",
                       "inputs": {"filename_prefix": "pipeline_comp", "images": ["4", 0]}}
            return wf

        # Harmonize: run a low-denoise img2img pass to blend the element into the scene
        wf["5"]  = {"class_type": "CheckpointLoaderSimple",
                    "inputs": {"ckpt_name": model}}
        wf["6"]  = {"class_type": "CLIPTextEncode",
                    "inputs": {"clip": ["5", 1],
                               "text": prompt or "matching lighting, same art style, seamless"}}
        wf["7"]  = {"class_type": "CLIPTextEncode",
                    "inputs": {"clip": ["5", 1],
                               "text": "seam, artifact, mismatched lighting, inconsistent style"}}
        wf["8"]  = {"class_type": "VAEEncodeTiled",
                    "inputs": {"pixels": ["4", 0], "vae": ["5", 2], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
        wf["9"]  = {"class_type": "KSampler",
                    "inputs": {
                        "model": ["5", 0], "positive": ["6", 0], "negative": ["7", 0],
                        "latent_image": ["8", 0],
                        "seed": seed, 
                        "steps": steps, "cfg": cfgv,
                        "sampler_name": "dpmpp_2m", "scheduler": "karras",
                        "denoise": denoise,
                    }}
        wf["10"] = {"class_type": "VAEDecode",
                    "inputs": {"samples": ["9", 0], "vae": ["5", 2]}}
        wf["11"] = {"class_type": "SaveImage",
                    "inputs": {"filename_prefix": "pipeline_comp", "images": ["10", 0]}}

        if method == "inpaint":
            # Inpaint mode: mask from element alpha → constrain KSampler to repainted region.
            # Replace node 8 cleanly (new dict) rather than mutating in-place.
            wf["12"] = {"class_type": "ImageToMask",
                        "inputs": {"image": ["2", 0], "channel": "alpha"}}
            wf["13"] = {"class_type": "GrowMask",
                        "inputs": {"mask": ["12", 0], "expand": 12, "tapered_corners": True}}
            wf["8"] = {"class_type": "VAEEncodeForInpaint",
                       "inputs": {"pixels": ["4", 0], "vae": ["5", 2],
                                  "mask": ["13", 0], "grow_mask_by": 6}}

        return wf

    # ── Effects (VFX composite — particle/sim renders from Houdini, Blender, etc.) ───

    # ── Sequence (image-to-video via AnimateDiff / CogVideoX) ────────────────

    def _sequence(self, cfg, mode, data, img, mesh):
        wan_models = data.get("wan_models_available", [])
        # Default to wan21 when models are present — it's the only method that
        # actually animates the concept image rather than generating from text.
        default_method = "wan21" if wan_models else "animatediff"
        method     = cfg.get("method", default_method)
        vhs        = data.get("vhs_available", True)
        ad_ok      = data.get("animatediff_available", True)
        sd15_ckpts = data.get("sd15_checkpoints", [])

        if method == "wan21" or (method == "animatediff" and wan_models and not ad_ok):
            return self._sequence_wan(cfg, img, vhs_available=vhs, data=data)
        if method == "sdxl_vid":
            return self._sequence_sdxl(cfg, img, vhs_available=vhs, data=data)
        # AnimateDiff requires: (1) ADE nodes installed, (2) an SD1.5 checkpoint
        if not ad_ok or not sd15_ckpts:
            return self._sequence_sdxl(cfg, img, vhs_available=vhs, data=data)
        return self._sequence_animatediff(cfg, img, vhs_available=vhs, sd15_ckpts=sd15_ckpts)

    def _sequence_sdxl(self, cfg, img, vhs_available: bool = True, data: dict | None = None):
        """SDXL multi-frame video — uses VHS_VideoCombine for MP4, falls back to SaveAnimatedWEBP."""
        story      = cfg.get("story",        "cinematic camera movement, smooth")
        motion     = cfg.get("motion_style", "smooth")
        fps        = int(cfg.get("fps",         24))
        num_frames = int(cfg.get("num_frames",  24))
        steps      = int(cfg.get("steps",       20))
        model      = cfg.get("model",           "Juggernaut-XL_v9.safetensors")
        # Auto-select checkpoint when default is not present
        all_ckpts  = (data or {}).get("all_checkpoints", [])
        if all_ckpts and model not in all_ckpts:
            _sdxl_kw = ("xl", "sdxl", "juggernaut", "realvis", "playground", "dreamshaperxl",
                        "flux", "sd3", "cascade", "aura", "hunyuan", "kolors")
            sdxl     = [c for c in all_ckpts if any(k in c.lower() for k in _sdxl_kw)]
            model    = sdxl[0] if sdxl else all_ckpts[0]
        seed       = self._resolve_seed(cfg)

        motion_prompts = {
            "smooth":  "smooth cinematic camera movement, slow pan, film grain",
            "dynamic": "fast dynamic motion, quick action, energetic",
            "static":  "static ambient scene, gentle parallax, minimal motion",
            "dolly":   "slow dolly push-in, camera moves toward subject",
            "orbit":   "orbital camera, circles subject smoothly",
        }
        motion_suffix = motion_prompts.get(motion, "cinematic movement")
        prompt        = f"{story}, {motion_suffix}" if story else motion_suffix
        negative      = "watermark, text, blurry, static, still image, low quality"

        wf: dict = {
            "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": model}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": prompt}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": negative}},
        }

        if img:
            # img2vid: encode reference frame and run batch KSampler at low denoise
            wf["10"] = {"class_type": "LoadImage",      "inputs": {"image": self._img_path(img)}}
            wf["13"] = {"class_type": "ImageScale",     "inputs": {"image": ["10", 0], "upscale_method": "bilinear",
                                                                    "width": 1024, "height": 576, "crop": "disabled"}}
            wf["11"] = {"class_type": "VAEEncodeTiled", "inputs": {"pixels": ["13", 0], "vae": ["1", 2], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
            wf["12"] = {"class_type": "RepeatLatentBatch", "inputs": {"samples": ["11", 0], "amount": num_frames}}
            latent_ref = ["12", 0]
            denoise    = 0.70
        else:
            wf["4"] = {"class_type": "EmptyLatentImage",
                       "inputs": {"width": 1024, "height": 576, "batch_size": num_frames}}
            latent_ref = ["4", 0]
            denoise    = 1.0

        wf["5"] = {"class_type": "KSampler",
                   "inputs": {
                       "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                       "latent_image": latent_ref,
                       "seed": seed, 
                       "steps": steps, "cfg": 7.0,
                       "sampler_name": "dpmpp_2m", "scheduler": "karras",
                       "denoise": denoise,
                   }}
        wf["6"] = {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}}
        if vhs_available:
            wf["7"] = {"class_type": "VHS_VideoCombine",
                       "inputs": {
                           "images": ["6", 0], "frame_rate": fps,
                           "loop_count": 0, "filename_prefix": "pipeline_seq",
                           "format": "video/h264-mp4", "pingpong": False, "save_output": True,
                       }}
        else:
            wf["7"] = {"class_type": "SaveAnimatedWEBP",
                       "inputs": {
                           "images": ["6", 0], "filename_prefix": "pipeline_seq",
                           "fps": fps, "lossless": False, "quality": 85, "method": "default",
                       }}
        return wf

    def _sequence_animatediff(self, cfg, img, vhs_available: bool = True, sd15_ckpts: list | None = None):
        """AnimateDiff img2vid with temporal context windows — creates smooth motion from a source image.

        Uses ADE_AnimateDiffUniformContextOptions (context_length=16, overlap=4) so every
        frame attends to its neighbours — no more slideshow effect. Requires:
          - an SD1.5 checkpoint (auto-selected from sd15_ckpts, falls back to v1-5-pruned.ckpt)
          - mm_sd_v15_v2.ckpt (motion module, in models/animatediff_models/)
        """
        story      = cfg.get("story",        "")
        motion     = cfg.get("motion_style", "smooth")
        fps        = int(cfg.get("fps",         24))
        num_frames = min(int(cfg.get("num_frames", 24)), 48)  # cap at 48 for memory
        steps      = int(cfg.get("steps",       25))
        seed       = self._resolve_seed(cfg)

        # Pick the best available SD1.5 checkpoint
        _preferred = ("v1-5-pruned.ckpt", "v1-5-pruned-emaonly.ckpt", "v1-5-pruned-emaonly.safetensors")
        sd15_model = "v1-5-pruned.ckpt"
        if sd15_ckpts:
            for pref in _preferred:
                if pref in sd15_ckpts:
                    sd15_model = pref
                    break
            else:
                sd15_model = sd15_ckpts[0]

        motion_prompts = {
            "smooth":  "smooth cinematic camera movement, slow dolly, fluid motion, temporal consistency",
            "dynamic": "energetic dynamic motion, fast camera, action sequence, sharp movement",
            "static":  "gentle ambient motion, subtle parallax, peaceful, minimal camera movement",
            "dolly":   "slow dolly push-in, camera gradually approaching subject, smooth zoom",
            "orbit":   "smooth orbital camera movement, circling the subject, 360 pan",
        }
        motion_suffix = motion_prompts.get(motion, "smooth cinematic motion, temporal consistency")
        full_prompt   = f"{story}, {motion_suffix}, masterpiece, best quality" if story else \
                        f"{motion_suffix}, masterpiece, best quality"
        negative      = ("watermark, text, blur, low quality, still, static, frozen, jitter, "
                         "flicker, distortion, abrupt cut, discontinuity")

        wf: dict = {
            "1":  {"class_type": "CheckpointLoaderSimple",
                   "inputs":     {"ckpt_name": sd15_model}},
            "2":  {"class_type": "CLIPTextEncode",
                   "inputs":     {"clip": ["1", 1], "text": full_prompt}},
            "3":  {"class_type": "CLIPTextEncode",
                   "inputs":     {"clip": ["1", 1], "text": negative}},
            # Temporal context: 16-frame window with 4-frame overlap ensures every
            # frame blends smoothly into its neighbours via the motion module's attention
            "20": {"class_type": "ADE_AnimateDiffUniformContextOptions",
                   "inputs":     {
                       "context_length":     16,
                       "context_stride":     1,
                       "context_overlap":    4,
                       "context_schedule":   "uniform",
                       "closed_loop":        False,
                   }},
            # Load motion module on SD1.5, wired to the context options
            "21": {"class_type": "ADE_AnimateDiffLoaderWithContext",
                   "inputs":     {
                       "model":           ["1", 0],
                       "model_name":      "mm_sd_v15_v2.ckpt",
                       "beta_schedule":   "sqrt_linear (AnimateDiff)",
                       "context_options": ["20", 0],
                   }},
        }

        if img:
            # img2vid: encode source frame as init latent — motion module creates flow from it
            wf["10"] = {"class_type": "LoadImage",
                        "inputs":     {"image": self._img_path(img)}}
            wf["11"] = {"class_type": "ImageScale",
                        "inputs":     {"image": ["10", 0], "upscale_method": "lanczos",
                                       "width": 512, "height": 512, "crop": "center"}}
            wf["12"] = {"class_type": "VAEEncodeTiled",
                        "inputs":     {"pixels": ["11", 0], "vae": ["1", 2],
                                       "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
            wf["13"] = {"class_type": "RepeatLatentBatch",
                        "inputs":     {"samples": ["12", 0], "amount": num_frames}}
            latent  = ["13", 0]
            denoise = 0.75   # preserve subject identity while adding motion
        else:
            wf["4"] = {"class_type": "EmptyLatentImage",
                       "inputs":     {"width": 512, "height": 512, "batch_size": num_frames}}
            latent  = ["4", 0]
            denoise = 1.0

        wf["5"] = {"class_type": "KSampler",
                   "inputs":     {
                       "model":         ["21", 0],
                       "positive":      ["2",  0],
                       "negative":      ["3",  0],
                       "latent_image":  latent,
                       "seed":          seed,
                       "steps":         steps,
                       "cfg":           7.0,
                       "sampler_name":  "dpmpp_2m",
                       "scheduler":     "karras",
                       "denoise":       denoise,
                       
                   }}
        wf["6"] = {"class_type": "VAEDecodeTiled",
                   "inputs":     {"samples": ["5", 0], "vae": ["1", 2],
                                  "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
        if vhs_available:
            wf["7"] = {"class_type": "VHS_VideoCombine",
                       "inputs":     {
                           "images":            ["6", 0],
                           "frame_rate":        fps,
                           "loop_count":        0,
                           "filename_prefix":   "pipeline_seq",
                           "format":            "video/h264-mp4",
                           "pingpong":          False,
                           "save_output":       True,
                       }}
        else:
            wf["7"] = {"class_type": "SaveAnimatedWEBP",
                       "inputs":     {"images": ["6", 0], "filename_prefix": "pipeline_seq",
                                      "fps": fps, "lossless": False, "quality": 85, "method": "default"}}
        return wf

    def _sequence_wan(self, cfg, img, vhs_available: bool = True, data: dict | None = None):
        """Wan2.1 image-to-video — native ComfyUI support, best local quality on M1 Max 64GB.

        Uses WanImageToVideo with UMT5-XXL text encoder + CLIP Vision for image conditioning.
        Default: 832×480, 81 frames (~3.4 s at 24 fps). Requires:
          - wan2.1_i2v_480p_14B_fp16.safetensors  (diffusion_models/)
          - umt5_xxl_fp16.safetensors             (text_encoders/)
          - clip_vision_h.safetensors         (clip_vision/)
          - wan_2.1_vae.safetensors           (vae/)
        """
        story   = cfg.get("story",        "cinematic motion, smooth")
        motion  = cfg.get("motion_style", "smooth")
        fps     = int(cfg.get("fps",        24))
        length  = int(cfg.get("num_frames", 81))
        steps   = int(cfg.get("steps",      20))
        width   = int(cfg.get("width",     832))
        height  = int(cfg.get("height",    480))
        seed    = self._resolve_seed(cfg)

        # Wan2.1 requires length ≡ 1 (mod 4)
        if (length - 1) % 4 != 0:
            length = ((length - 1) // 4) * 4 + 1
        length = max(5, length)

        motion_prompts = {
            "smooth":  "smooth cinematic camera motion, steady, natural movement",
            "dynamic": "energetic dynamic motion, fast action, kinetic",
            "static":  "gentle ambient motion, subtle parallax, peaceful",
            "dolly":   "slow dolly push-in, camera moving toward subject",
            "orbit":   "smooth orbital camera movement, circling the subject",
        }
        motion_suffix = motion_prompts.get(motion, "smooth cinematic motion")
        positive = f"{story}, {motion_suffix}" if story else motion_suffix
        # Wan2.1's UMT5 encoder works best with concise motion descriptions.
        # The concept image already encodes appearance — keep text purely motion-focused.
        positive = self._cap(positive, max_chars=200)
        negative = "watermark, text, blurry, low quality, still image, bad anatomy, duplicate"

        # Auto-select model: prefer 14B, fall back to 1.3B if configured smaller
        _available_unet = (data or {}).get("wan_models_available", [])
        _default_unet = "wan2.1_i2v_480p_14B_fp16.safetensors"
        if _available_unet and _default_unet not in _available_unet:
            _default_unet = next(
                (m for m in _available_unet if "wan" in m.lower() and "i2v" in m.lower()),
                _available_unet[0] if _available_unet else _default_unet,
            )
        unet_model   = cfg.get("wan_model",  _default_unet)
        clip_model   = cfg.get("wan_clip",   "umt5_xxl_fp16.safetensors")
        vision_model = cfg.get("wan_vision", "clip_vision_h.safetensors")
        vae_model    = cfg.get("wan_vae",    "wan_2.1_vae.safetensors")

        wf: dict = {
            "1": {"class_type": "UNETLoader",       "inputs": {"unet_name": unet_model, "weight_dtype": "default"}},
            "2": {"class_type": "CLIPLoader",       "inputs": {"clip_name": clip_model, "type": "wan"}},
            "3": {"class_type": "VAELoader",        "inputs": {"vae_name": vae_model}},
            "4": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": vision_model}},
            "5": {"class_type": "CLIPTextEncode",   "inputs": {"clip": ["2", 0], "text": positive}},
            "6": {"class_type": "CLIPTextEncode",   "inputs": {"clip": ["2", 0], "text": negative}},
        }

        if img:
            wf["7"]  = {"class_type": "LoadImage",        "inputs": {"image": self._img_path(img)}}
            wf["8"]  = {"class_type": "ImageScale",       "inputs": {"image": ["7", 0],
                                                                       "upscale_method": "lanczos",
                                                                       "width": width, "height": height,
                                                                       "crop": "disabled"}}
            wf["9"]  = {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["4", 0],
                                                                       "image": ["8", 0], "crop": "center"}}
            wf["10"] = {"class_type": "WanImageToVideo",  "inputs": {
                "positive": ["5", 0], "negative": ["6", 0], "vae": ["3", 0],
                "width": width, "height": height, "length": length, "batch_size": 1,
                "clip_vision_output": ["9", 0], "start_image": ["8", 0],
            }}
        else:
            wf["10"] = {"class_type": "WanImageToVideo", "inputs": {
                "positive": ["5", 0], "negative": ["6", 0], "vae": ["3", 0],
                "width": width, "height": height, "length": length, "batch_size": 1,
            }}

        # WanImageToVideo outputs: slot 0 = positive (CONDITIONING),
        #                          slot 1 = negative (CONDITIONING),
        #                          slot 2 = latent   (LATENT)
        # CFGGuider consumes the modified conditioning from WanImageToVideo (slots 0+1).
        # SamplerCustomAdvanced receives the initial latent from slot 2.
        cfg_scale = float(cfg.get("guidance", 6.0))
        wf["11"] = {"class_type": "RandomNoise",          "inputs": {"noise_seed": seed}}
        wf["12"] = {"class_type": "CFGGuider",            "inputs": {
            "model": ["1", 0], "positive": ["10", 0], "negative": ["10", 1], "cfg": cfg_scale,
        }}
        wf["13"] = {"class_type": "KSamplerSelect",       "inputs": {"sampler_name": "euler"}}
        wf["14"] = {"class_type": "BasicScheduler",       "inputs": {
            "model": ["1", 0], "scheduler": "simple", "steps": steps, "denoise": 1.0,
        }}
        wf["15"] = {"class_type": "SamplerCustomAdvanced", "inputs": {
            "noise": ["11", 0], "guider": ["12", 0], "sampler": ["13", 0],
            "sigmas": ["14", 0], "latent_image": ["10", 2],
        }}
        wf["16"] = {"class_type": "VAEDecode", "inputs": {"samples": ["15", 0], "vae": ["3", 0]}}

        if vhs_available:
            wf["17"] = {"class_type": "VHS_VideoCombine", "inputs": {
                "images": ["16", 0], "frame_rate": fps,
                "loop_count": 0, "filename_prefix": "pipeline_wan",
                "format": "video/h264-mp4", "pingpong": False, "save_output": True,
            }}
        else:
            wf["17"] = {"class_type": "SaveAnimatedWEBP", "inputs": {
                "images": ["16", 0], "filename_prefix": "pipeline_wan",
                "fps": fps, "lossless": False, "quality": 85, "method": "default",
            }}
        return wf

    # ── Script (handled by server — returns story data, not a ComfyUI workflow) ──

    def _script(self, cfg, mode, data, img, mesh):
        return None  # Server handles script nodes directly in _execute_script()

    # ── Audio (handled by server, not ComfyUI) ────────────────────────────────

    def _audio(self, cfg, mode, data, img, mesh):
        return {"__audio_request__": True}

    # ── Lip Sync (SadTalker / Wav2Lip via ComfyUI) ────────────────────────────

    def _lipsync(self, cfg, mode, data, img, mesh):
        """Animate a face image to match audio using SadTalker or Wav2Lip.

        Requires:
          - upstream image (rendered face / character)
          - data["audioFile"]: filename of audio uploaded to ComfyUI's input dir
            (injected by _execute_node before calling builder.build)
        """
        if not img:
            return None
        audio_file = data.get("audioFile")
        if not audio_file:
            return None

        method       = cfg.get("method",           "sadtalker")
        expr_scale   = float(cfg.get("expression_scale", 1.0))
        still_mode   = cfg.get("still_mode",       "false") == "true"
        pose_style   = int(cfg.get("pose_style",   0))
        face_enhance = cfg.get("face_enhance",     "true") == "true"

        # VHS_LoadAudio reads from ComfyUI's input directory by filename.
        wf: dict = {
            "1": {"class_type": "LoadImage",
                  "inputs": {"image": self._img_path(img)}},
            "2": {"class_type": "VHS_LoadAudio",
                  "inputs": {"audio_file": audio_file, "seek_seconds": 0.0}},
        }

        if method == "wav2lip":
            wf["3"] = {"class_type": "Wav2Lip",
                       "inputs": {
                           "face":         ["1", 0],
                           "audio":        ["2", 0],
                           "mode":         "accurate",
                           "face_restore": face_enhance,
                       }}
            video_src = ["3", 0]
        else:
            # SadTalker — ComfyUI-SadTalker custom node
            wf["3"] = {"class_type": "SadTalker",
                       "inputs": {
                           "source_image":    ["1", 0],
                           "driven_audio":    ["2", 0],
                           "expression_scale": expr_scale,
                           "still_mode":      still_mode,
                           "pose_style":      pose_style,
                           "preprocess":      "crop",
                           "size":            256,
                           "face3dvis":       False,
                           "enhancer":        "gfpgan" if face_enhance else "",
                       }}
            video_src = ["3", 0]

        vhs_available = data.get("vhs_available", True)
        if vhs_available:
            wf["4"] = {"class_type": "VHS_VideoCombine",
                       "inputs": {
                           "images":          video_src,
                           "frame_rate":      25,
                           "loop_count":      0,
                           "filename_prefix": "pipeline_lipsync",
                           "format":          "video/h264-mp4",
                           "pingpong":        False,
                           "save_output":     True,
                       }}
        else:
            wf["4"] = {"class_type": "SaveAnimatedWEBP",
                       "inputs": {
                           "images":          video_src,
                           "filename_prefix": "pipeline_lipsync",
                           "fps":             25.0,
                           "lossless":        False,
                           "quality":         85,
                           "method":          "default",
                       }}
        return wf

    # ── Media (Audio + auto LipSync in one node) ─────────────────────────────

    def _media(self, cfg, mode, data, img, mesh):
        """Combined audio + lip-sync stage.
        Returns __audio_request__ (handled server-side) — lipsync chaining is done
        in pipeline_server._execute_media() after audio generation completes.
        """
        return {"__audio_request__": True, "__media__": True}

    # ── Marketing (social export / brand poster / product placement) ──────────

    def _marketing(self, cfg, mode, data, img, mesh):
        """Generate brand marketing assets from a final render.

        marketing_mode:
          social     — PIL resize/crop to platform canvas (server-side, no ComfyUI)
          poster     — img2img with tagline-informed prompt (ComfyUI)
          placement  — composite render into a scene/mockup (ComfyUI)
          trailer    — note: handled server-side via ffmpeg (returns __trailer_request__)
        """
        mkt_mode = cfg.get("marketing_mode", "social")

        # Social export is PIL-only — signal server-side handler
        if mkt_mode == "social":
            return {"__social_export__": True}

        if mkt_mode == "trailer":
            return {"__trailer_request__": True}

        if not img:
            return None

        model      = cfg.get("checkpoint", "Juggernaut-XL_v9.safetensors")
        tagline    = cfg.get("tagline",    "")
        style_p    = cfg.get("style_prompt", "cinematic brand design, high quality, professional")
        base_prompt = f"{style_p}, {tagline}" if tagline else style_p
        negative   = "watermark, text artifacts, blurry, low quality, unprofessional"
        seed       = self._resolve_seed(cfg)

        if mkt_mode == "poster":
            # img2img pass with brand-style conditioning
            denoise = 0.55
            wf: dict = {
                "1":  {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": model}},
                "2":  {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": base_prompt}},
                "3":  {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": negative}},
                "10": {"class_type": "LoadImage",      "inputs": {"image": self._img_path(img)}},
                "11": {"class_type": "ImageScale",     "inputs": {"image": ["10", 0], "upscale_method": "lanczos",
                                                                   "width": 1344, "height": 768, "crop": "center"}},
                "12": {"class_type": "VAEEncodeTiled", "inputs": {"pixels": ["11", 0], "vae": ["1", 2],
                                                                   "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}},
                "5":  {"class_type": "KSampler",
                       "inputs": {"model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                                  "latent_image": ["12", 0], "seed": seed,
                                  
                                  "steps": 25, "cfg": 7.5, "denoise": denoise,
                                  "sampler_name": "dpmpp_2m", "scheduler": "karras"}},
                "6":  {"class_type": "VAEDecode",  "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
                "7":  {"class_type": "SaveImage",  "inputs": {"filename_prefix": "pipeline_marketing",
                                                               "images": ["6", 0]}},
            }
            return wf

        # placement — composite render into a scene photo
        scene_file = data.get("zone1File")
        if not scene_file:
            # No scene provided — fall back to poster mode
            return self._marketing({**cfg, "marketing_mode": "poster"}, mode, data, img, mesh)

        denoise = 0.45
        wf = {
            "1":  {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": model}},
            "2":  {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1],
                   "text": f"product placement, {base_prompt}, seamless composite, matching lighting"}},
            "3":  {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": negative}},
            # Load scene background
            "10": {"class_type": "LoadImage",  "inputs": {"image": scene_file}},
            "11": {"class_type": "ImageScale", "inputs": {"image": ["10", 0], "upscale_method": "lanczos",
                                                           "width": 1344, "height": 768, "crop": "center"}},
            # Load render (the product / character to place)
            "20": {"class_type": "LoadImage",  "inputs": {"image": self._img_path(img)}},
            "21": {"class_type": "ImageScale", "inputs": {"image": ["20", 0], "upscale_method": "lanczos",
                                                           "width": 672, "height": 384, "crop": "center"}},
            # Blend product onto scene at 80% opacity
            "22": {"class_type": "ImageBlend", "inputs": {"image1": ["11", 0], "image2": ["21", 0],
                                                           "blend_factor": 0.80, "blend_mode": "normal"}},
            "12": {"class_type": "VAEEncodeTiled", "inputs": {"pixels": ["22", 0], "vae": ["1", 2],
                                                               "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}},
            "5":  {"class_type": "KSampler",
                   "inputs": {"model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                              "latent_image": ["12", 0], "seed": seed,
                              
                              "steps": 25, "cfg": 7.0, "denoise": denoise,
                              "sampler_name": "dpmpp_2m", "scheduler": "karras"}},
            "6":  {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
            "7":  {"class_type": "SaveImage", "inputs": {"filename_prefix": "pipeline_marketing",
                                                          "images": ["6", 0]}},
        }
        return wf

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _img_path(img: dict) -> str:
        """Return the ComfyUI annotated filepath for a LoadImage node.

        Images that came from a previous stage live in ComfyUI's *output*
        directory.  LoadImage's VALIDATE_INPUTS uses
        folder_paths.exists_annotated_filepath(), which defaults to the
        *input* directory — so passing a bare filename for an output image
        fails validation with "Custom validation failed for node".

        The fix: append " [output]" (or " [output/subfolder]") so ComfyUI
        resolves the path in the correct directory.

        User-uploaded files (directionFile, importFile, vfxFile) are already
        copied to ComfyUI's input directory via /upload/image, so they need
        no annotation.
        """
        fname     = img["filename"]
        img_type  = img.get("img_type", img.get("type", "output"))
        subfolder = img.get("subfolder", "")

        if img_type == "input":
            return f"{subfolder}/{fname}" if subfolder else fname

        # Normalize any pipeline result type (e.g. "image") to ComfyUI's "output".
        # Only ComfyUI's actual directory names are valid annotation suffixes.
        if img_type not in ("output", "temp"):
            img_type = "output"

        if subfolder:
            return f"{fname} [{img_type}/{subfolder}]"
        return f"{fname} [{img_type}]"

    @staticmethod
    def _seed() -> int:
        return random.randint(0, 2**32 - 1)

    @classmethod
    def _resolve_seed(cls, cfg: dict) -> int:
        """Honor a user-locked seed if cfg has a valid one, else roll a fresh random seed.
        Blank / -1 / non-numeric all mean "random". A locked seed is what turns generation
        from a gamble into controlled iteration: same seed + same inputs = same image, so any
        single input change produces a visible, attributable effect instead of seed noise."""
        raw = cfg.get("seed", None)
        if raw in (None, "", -1, "-1"):
            return cls._seed()
        try:
            s = int(raw)
        except (TypeError, ValueError):
            return cls._seed()
        return cls._seed() if s < 0 else s % (2**32)

    @staticmethod
    def _find(upstream: dict, out_type: str) -> Optional[dict]:
        """Return the first upstream output matching a given type."""
        for v in upstream.values():
            if v and v.get("type") == out_type:
                return v
        return None
