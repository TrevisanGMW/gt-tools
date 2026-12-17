"""
Repair registry: the fixes a patch step can name, their parameters and presets, and the order
in which to try them for each check (the fallback ladder). Pure data plus small lookups.

A step picks a preset with ``"preset": "<name>"``; its own ``params`` override the preset.
"""

from . import fixes

DEFAULT_PRESET = "default"


class FixDefinition:
    """Describes one fix."""

    def __init__(self, key, label, summary, function, parameters, checks, needs_nodes, side_effects, presets=None):
        """Initializes the definition.

        Args:
            key (str): Stable fix key used in patch files.
            label (str): Readable name.
            summary (str): What the fix does.
            function (callable): ``function(scene, frames, nodes, params)``.
            parameters (dict): Parameter name to (default, description).
            checks (list): Check keys the fix is meant for.
            needs_nodes (str): How the fix picks its nodes.
            side_effects (str): What to watch for after using it.
            presets (dict, optional): Preset name to (params, description). "default" is implied.
        """
        self.key = key
        self.label = label
        self.summary = summary
        self.function = function
        self.parameters = parameters
        self.checks = list(checks)
        self.needs_nodes = needs_nodes
        self.side_effects = side_effects
        self.presets = {DEFAULT_PRESET: ({}, "The parameter defaults.")}
        self.presets.update(presets or {})

    def get_defaults(self):
        """Gets the default parameter values.

        Returns:
            dict: Parameter name to default value.
        """
        return dict((name, value[0]) for name, value in self.parameters.items())

    def get_preset(self, preset_name):
        """Gets a preset's parameters.

        Args:
            preset_name (str): Preset name (empty = default).

        Returns:
            dict: Preset parameters.

        Raises:
            KeyError: When the preset is unknown.
        """
        name = str(preset_name or DEFAULT_PRESET).strip().lower()
        if name not in self.presets:
            raise KeyError(f'Unknown {self.key} preset "{preset_name}". Presets: {", ".join(self.presets)}.')
        return dict(self.presets[name][0])

    def merge_params(self, params, preset_name=""):
        """Merges defaults, then the preset, then the step's own parameters.

        Args:
            params (dict): Step parameters.
            preset_name (str): Preset name.

        Returns:
            dict: Merged parameters.
        """
        merged = self.get_defaults()
        merged.update(self.get_preset(preset_name))
        merged.update(params or {})
        return merged


BODY_LIMITS = {
    "strength": (0.5, "Fraction of the requested pelvis adjustment, from zero to one."),
    "max_body_ratio": (0.02, "Maximum pelvis offset as a fraction of leg length, capped at 0.05."),
}
SUPPORT_PARAMS = {
    "side": ("auto", "Support side supplied by a contact event or an explicit left or right selection."),
    "marker": ("auto", "Use the event marker or select foot, toe or heel."),
    "pin_at": ("anchor", "Use the event anchor, still, start, end or average."),
    "pin_height": (True, "Hold marker height as well as its floor-plane position."),
    "blend_in": (3, "Entry frames inside the contact interval."),
    "blend_out": (3, "Release frames inside the contact interval."),
    "step_lift": (False, "Allow a step arc while releasing the pin."),
    "max_extension": (0.997, "Maximum fraction of leg length during a support correction."),
    "release_frames": (2, "Anticipate the reach limit by this many frames."),
    "compensate": (False, "Use limited pelvis motion and solve both legs."),
    **BODY_LIMITS,
}

FIXES = [
    FixDefinition(
        key="stance_cleanup", label="Stance Cleanup", function=fixes.stance_cleanup,
        summary="Separate short steps and stabilize planted markers across the clip, including uncertain contacts.",
        parameters={
            "strength": (0.8, "Fraction of planar drift to correct, between zero and one."),
            "limit": (0.04, "Maximum horizontal shift in leg lengths, up to 0.06."),
            "clearance": (0.045, "Maximum step lift in leg lengths, up to 0.08. Zero disables lifts."),
            "settle": (False, "Also ease the hips down through brief hovers."),
        },
        presets={"support": ({"settle": True}, "Include small corrections for short gaps in support."),
                 "light": ({"limit": 0.028, "clearance": 0.06}, "Limit ankle displacement more tightly.")},
        checks=["planted_foot_drift"], needs_nodes="mapped biped with both toes and heels",
        side_effects="Inspect intentional shuffles, pivots and knee bends. This option includes review contacts.",
    ),
    FixDefinition(
        key="support_lock", label="Support Lock", function=fixes.support_lock,
        summary="Anchor the supporting toe, heel or ankle through an interval.",
        parameters=dict(SUPPORT_PARAMS), checks=["loss_of_support", "planted_foot_drift"],
        needs_nodes="mapped side or explicit leg chain", side_effects="Inspect knee reach and foot roll.",
        presets={"compensate": ({"compensate": True}, "Allow a small pelvis correction with both legs solved."),
                 "still": ({"pin_at": "still"}, "Use the quietest marker position.")},
    ),
    FixDefinition(
        key="weight_transfer", label="Weight Transfer", function=fixes.weight_transfer,
        summary="Extend support through a brief gap until the receiving foot lands.",
        parameters=dict(SUPPORT_PARAMS, use_landing=(False, "Ease into the landing position."),
                        max_body_ratio=(0.02, "Maximum pelvis shift as a fraction of leg length, up to 0.08 on roll."),
                        toe_release=(False, "Carry the toe correction into the measured swing.")),
        presets={"roll": ({"toe_release": True, "max_body_ratio": 0.08}, "Hold the toe and ease into swing."),
                 "landing": ({"use_landing": True}, "Anchor at the destination during the transfer.")},
        checks=["loss_of_support"], needs_nodes="mapped support side",
        side_effects="Review toe-off and the timing of the receiving foot.",
    ),
    FixDefinition(
        key="pelvis_stabilize", label="Pelvis Stabilize", function=fixes.pelvis_stabilize,
        summary="Ease vertical pelvis excursions with both ankle positions preserved.",
        parameters=dict(BODY_LIMITS), checks=["vertical_body_motion"], needs_nodes="hips and both legs",
        side_effects="May soften intentional body accents. Preview before use.",
    ),
    FixDefinition(
        key="foot_lock",
        label="Foot Lock",
        summary="Pins planted feet over a contact span with two-bone IK (thigh and knee rotate, bone lengths "
                "stay, the foot keeps its world rotation), blending in and out.",
        function=fixes.foot_lock,
        parameters={
            "marker": ("auto", "Use the event marker or select foot, toe or heel."),
            "side": ("auto", '"auto" follows the contact event or planted feet for legacy reports. '
                             'Choose "left", "right", or supply [thigh, knee, foot].'),
            "blend": (None, "Requested equal entry/release lengths, fitted inside the issue interval."),
            "blend_in": (None, "Requested entry frames; default 0.4 seconds, shortened to fit the issue."),
            "blend_out": (None, "Requested release frames; default 0.533 seconds, shortened to fit the issue."),
            "stagger": (None, "Requested foot timing offset; default 0.267 seconds, limited to the issue."),
            "max_extension": (0.98, "Maximum corrected leg reach as a fraction of combined bone length."),
            "release_extension": (None, "Reach (fraction of leg length) where the pin starts easing out so the "
                                        "leg never overstretches; defaults to max_extension, 0 turns it off."),
            "release_frames": (None, "Frames used to ease out of the pin before the reach limit; "
                                     "default 0.2 seconds."),
            "step_lift": (True, "Lift the foot in an arc when a lock transition travels far enough to read "
                                "as a step; short or small transitions still slide."),
            "step_min_frames": (None, "Shortest transition that may step; default 0.267 seconds."),
            "step_min_travel": (0.06, "Shortest ground travel that steps, as a fraction of leg length."),
            "step_height": (0.3, "Lift height per unit of ground travel."),
            "step_max_height": (0.08, "Highest step lift as a fraction of leg length."),
            "lead_side": ("auto", '"auto" uses contact timing and motion, or choose "left" or "right".'),
            "pin_at": ("average", "Choose average, start, end, still or the reported contact anchor (anchor)."),
            "pin_height": (False, "Also pin the height (planted-foot jitter); off keeps heel/toe roll."),
            "min_height": (None, "Lowest allowed foot height in scene units (fixes a sinking foot)."),
            "extend_contact": (False, "Retained for saved recipes; cannot expand a foot-lock issue interval."),
            "extend_max": (30, "Retained for saved recipes; foot locks always stay inside the reported interval."),
        },
        presets={
            "contact": ({"extend_contact": True}, "Lock contact within the reported issue interval."),
            "still": ({"pin_at": "still", "extend_contact": True}, "Pin where the foot is most still."),
            "planted": ({"pin_height": True, "extend_contact": True}, "Pin height too (jitter, flicker)."),
            "start": ({"pin_at": "start"}, "Pin at the first frame (slide that starts late)."),
            "slide_only": ({"step_lift": False}, "Never lift the foot; every transition slides into place."),
        },
        checks=["foot_slide", "planted_foot_jitter", "contact_flicker", "ground_penetration", "planted_foot_drift"],
        needs_nodes="none (side auto), side, or nodes [thigh, knee, foot]",
        side_effects="Short or unsafe intervals are skipped. Easing cannot extend beyond the reported issue.",
    ),
    FixDefinition(
        key="contact_settle",
        label="Contact Settle",
        summary="Removes contact flicker: measures contact like the checks, picks one clean down/up state per "
                "frame (taps are removed; real steps, landings and lift-offs stay), then lowers and holds down "
                "frames on the floor and lifts up frames clear, moving only that leg with two-bone IK.",
        function=fixes.contact_settle,
        parameters={
            "side": ("auto", '"left", "right", or "auto" (the feet whose contact toggles in the span).'),
            "mode": ("auto", '"auto" (closest clean plan), "down" (keep down), or "up".'),
            "min_state_seconds": (0.2, "auto: shortest down or up run kept inside the span (shorter runs are taps "
                                       "and are removed; real steps stay). 0 allows only one change."),
            "blend": (6, "Frames to blend in before and out after the span (6 scored best on real takes)."),
            "hold": (True, "Hold down frames in place along the ground (no sliding while down)."),
            "extend_max": (20, "Most frames a hold continues past the span while the foot stays on the floor."),
            "down_ratio": (0.5, "Down frames go to this fraction of the firm-contact height."),
            "up_ratio": (1.25, "Up frames go to this multiple of the contact height."),
            "height_ratio": (0.06, "Contact height as a fraction of leg length; match the preset's "
                                   "contact_height_ratio when it is not the default."),
            "min_base_speed": (0.5, "Match the preset's contact_min_base_speed when it is not the default."),
            "transition": (6, "Up frames used to ease the foot off a held pin (and its height) where the plan "
                              "switches between down and up; 0 jumps in one frame."),
            "guard": (True, "Leave a leg unchanged when its settled foot or knee would jump in one frame."),
        },
        presets={
            "down": ({"mode": "down"}, "Keep the foot planted through the whole span."),
            "up": ({"mode": "up"}, "Keep the foot in the air through the whole span."),
            "long": ({"blend": 10}, "Longer blends; helped some idles, hurt others (preview it)."),
            "short": ({"blend": 3}, "Shorter blends when the span sits between two real steps."),
        },
        checks=["contact_flicker"],
        needs_nodes="none (side auto), side, or nodes [thigh, knee, foot]; needs a skeleton template",
        side_effects="Lowering a hovering foot can add a little ground contact; holding may add slide at "
                     "the blend edges.",
    ),
    FixDefinition(
        key="hips_follow",
        label="Hips Follow",
        summary="Moves the body along the ground so the planted foot stays put, without bending the legs "
                "(for drift of the whole body during a contact).",
        function=fixes.hips_follow,
        parameters={
            "marker": ("auto", "Use the event marker or select foot, toe or heel."),
            "max_offset": (0.02, "Maximum event-based compensation as a fraction of leg length."),
            "side": ("auto", '"left", "right", or "auto" (planted feet).'),
            "pin_at": ("average", 'Where the foot is held: "average", "start", "end", or "still".'),
            "blend": (8, "Frames over which the offset fades in and out."),
        },
        presets={"still": ({"pin_at": "still"}, "Hold the foot where it is most still.")},
        checks=["foot_slide"],
        needs_nodes="optional [body node]; defaults to the hips role",
        side_effects="Shifts the path a little around the span; the other foot moves with the body.",
    ),
    FixDefinition(
        key="foot_floor_clamp",
        label="Foot Floor Clamp",
        summary="Lifts only a sinking foot with two-bone IK so it never goes below the floor; the body stays.",
        function=fixes.foot_floor_clamp,
        parameters={
            "side": ("auto", '"left", "right", or "auto" (every foot that goes below the floor in the span).'),
            "floor": (None, "Floor height in scene units. Default: the feet's low height percentile."),
            "margin": (0.0, "Extra height above the floor in scene units."),
            "blend": (3, "Frames to blend in before and out after the span."),
        },
        checks=["ground_penetration", "below_ground"],
        needs_nodes="none (side auto), side, or nodes [thigh, knee, foot]",
        side_effects="Bends the knee more; toes may still dip if the ankle is the only joint lifted.",
    ),
    FixDefinition(
        key="ground_snap",
        label="Ground Snap",
        summary="Moves the body (hips by default) up or down so the lowest foot/toe sits on the floor "
                "during the span, blending in and out.",
        function=fixes.ground_snap,
        parameters={
            "strength": (1.0, "Fraction of the vertical correction to apply, from zero to one."),
            "support_aware": (True, "Prefer sole markers on the supporting leg during single support."),
            "mode": ("both", '"raise" fixes sinking, "lower" fixes floating, "both" does both.'),
            "floor": (None, "Floor height in scene units. Default: 10th percentile of the lowest contact "
                            "over the clip (same idea as the checks)."),
            "contacts": (None, "Contact nodes. Default: foot and toe roles of the skeleton template."),
            "blend": (4, "Frames to blend in before and out after the span."),
            "smooth": (2, "Smoothing half width of the offset curve in frames."),
            "envelope": (0, "Above 0: follow the lowest (or highest) contact within this many frames instead "
                            "of every frame, so the body does not bob with each foot roll."),
        },
        presets={
            "raise": ({"mode": "raise"}, "Only lift (sinking)."),
            "lower": ({"mode": "lower", "envelope": 8}, "Lower floating motion without following each step."),
            "gentle": ({"mode": "lower", "strength": 0.7, "blend": 16, "smooth": 8, "envelope": 20,
                        "support_aware": False}, "Ease down toward the lowest sole over a wider window."),
        },
        checks=["below_ground", "floating", "ground_penetration", "contact_flicker"],
        needs_nodes="optional [body node]; defaults to the hips role",
        side_effects="Moves both feet; a planted foot may start sliding. Re-check foot_slide.",
    ),
    FixDefinition(
        key="spike_clamp",
        label="Spike Clamp",
        summary="Caps how fast the nodes move inside the span (factor x the typical step around it), "
                "flattening a pop while keeping the motion through the span.",
        function=fixes.spike_clamp,
        parameters={
            "channels": ("rotate", '"rotate", "translate", or "both".'),
            "factor": (1.5, "Largest step as a multiple of the median step around the span."),
            "find_source": (False, "Repair the node whose own local motion jumps (searched among the nodes and "
                                   "their parents) instead of the reported nodes; a parent pop is reported on "
                                   "its children."),
        },
        presets={"tight": ({"factor": 1.0}, "Cap at the typical step."),
                 "both": ({"channels": "both"}, "Rotation and translation (hips, root)."),
                 "source": ({"channels": "both", "find_source": True},
                            "Find the node that really jumps (a parent of the reported nodes) and cap it.")},
        checks=["position_pops", "rotation_pops"],
        needs_nodes="nodes (report offenders or role keys)",
        side_effects="A real fast move inside the span gets slowed down.",
    ),
    FixDefinition(
        key="span_bridge",
        label="Span Bridge",
        summary="Replaces the span with a smooth transition between the poses just before and after it "
                "(local rotations slerped, translations on a Hermite curve). strength < 1 pulls part way.",
        function=fixes.span_bridge,
        parameters={
            "channels": ("rotate", '"rotate", "translate", or "both".'),
            "strength": (1.0, "0-1. How far to move toward the bridge."),
            "ease": (0, "Frames to fade the bridge in and out inside the span (0 = full from the start)."),
            "find_source": (False, "Bridge the node whose own local motion jumps (searched among the nodes and "
                                   "their parents) instead of the reported nodes."),
        },
        presets={
            "eased": ({"ease": 2}, "Fade in and out inside the span."),
            "source": ({"channels": "both", "find_source": True},
                       "Find the node that really jumps (a parent of the reported nodes) and bridge it."),
            "partial": ({"strength": 0.5, "ease": 1}, "Pull half way (joint limits, wrists, head)."),
            "both": ({"channels": "both"}, "Rotation and translation (pops, invalid values on hips/root)."),
        },
        checks=["position_pops", "rotation_pops", "motion_hitches", "invalid_values", "knee_hyperextension",
                "knee_side_bend",
                "elbow_hyperextension", "elbow_side_bend", "wrist_bend", "forearm_twist", "head_turn",
                "leg_twist", "spine_twist", "twist_flip"],
        needs_nodes="nodes (report offenders or role keys)",
        side_effects="Removes any real motion inside the span; keep spans short (pops, a few frames).",
    ),
    FixDefinition(
        key="span_smooth",
        label="Span Smooth",
        summary="Gaussian-smooths the local motion of the nodes over the span, blending in and out.",
        function=fixes.span_smooth,
        parameters={
            "radius": (2, "Kernel half width in frames (bigger = smoother)."),
            "blend": (3, "Frames to blend in before and out after the span."),
            "channels": ("rotate", '"rotate", "translate", or "both" (use "both" on hips/root).'),
            "strength": (1.0, "0-1. How much of the smoothing to apply."),
            "adaptive": (False, "Smooth slow frames more than fast ones (keeps accents)."),
        },
        presets={
            "light": ({"radius": 1}, "Barely visible; small jitter."),
            "strong": ({"radius": 4, "blend": 4}, "Heavy jitter; can look floaty."),
            "adaptive": ({"radius": 3, "adaptive": True}, "Jitter during slow motion, accents kept."),
            "hitch": ({"radius": 2, "blend": 3, "channels": "both"}, "Spread a one-frame hitch over its neighbors."),
        },
        checks=["jitter", "planted_foot_jitter", "rotation_pops", "motion_hitches"],
        needs_nodes="nodes (report offenders or role keys)",
        side_effects="Softens fast accents; a large radius makes motion floaty.",
    ),
    FixDefinition(
        key="limit_clamp",
        label="Limit Clamp",
        summary="Rotates a knee or elbow back inside its limit where it bends too far backward or sideways "
                "(hinge axis learned from the clip, like the checks).",
        function=fixes.limit_clamp,
        parameters={
            "side": ("", '"left" or "right" (or use a report label such as "left knee" in "nodes").'),
            "joint": ("", '"knee" or "elbow".'),
            "measure": ("backward", '"backward" (hyperextension) or "side" (side bend).'),
            "limit": (None, "Largest allowed angle in degrees; use the check's threshold. Default 0 "
                            "(backward) or 30 (side)."),
            "margin": (2.0, "Degrees to stay under the limit."),
            "blend": (3, "Frames to blend in before and out after the span."),
            "keep_end": (False, "backward: flip the hinge forward by the same angle while the upper and end "
                                "joints stay in place (a planted foot or a hand on a prop does not move)."),
        },
        presets={
            "knee_keep_foot": ({"joint": "knee", "measure": "backward", "limit": 3.0, "keep_end": True},
                               "Knee hyperextension, the foot stays in place (planted feet)."),
            "knee": ({"joint": "knee", "measure": "backward", "limit": 3.0}, "Knee hyperextension."),
            "elbow": ({"joint": "elbow", "measure": "backward", "limit": 30.0}, "Elbow hyperextension."),
            "knee_side": ({"joint": "knee", "measure": "side", "limit": 40.0}, "Knee side bend."),
            "elbow_side": ({"joint": "elbow", "measure": "side", "limit": 55.0}, "Elbow side bend."),
        },
        checks=["knee_hyperextension", "elbow_hyperextension", "knee_side_bend", "elbow_side_bend"],
        needs_nodes='a label like "left knee", side + joint, or nodes [upper, hinge, lower]',
        side_effects="Children follow the hinge: a planted foot or a hand on a prop moves (add foot_lock).",
    ),
    FixDefinition(
        key="channel_restore",
        label="Channel Restore",
        summary="Finds the node whose own channel breaks (the reported nodes and their parents are searched) and "
                "puts it back: scale to its rest value (the clip median), NaN or infinite values bridged from "
                "the good frames around them.",
        function=fixes.channel_restore,
        parameters={
            "channels": ("scale", '"scale", "translate", "rotate", or "all".'),
            "only_invalid": (False, "Only replace NaN/infinite values (keep every finite value)."),
            "replace_driver": (False, "A channel driven by a node network (not keys) is baked to keys over the "
                                      "clip and its driver removed; off skips driven channels."),
            "blend": (2, "Frames to blend in before and out after each broken run."),
        },
        presets={"invalid": ({"channels": "all", "only_invalid": True, "replace_driver": True},
                             "Replace NaN/infinite values on any channel, even when a broken network drives it.")},
        checks=["scale_changes", "invalid_values"],
        needs_nodes="nodes (report offenders; their parents are searched too)",
        side_effects="Scale animated on purpose (squash and stretch) is flattened; driven channels become keys.",
    ),
    FixDefinition(
        key="bone_length_restore",
        label="Bone Length Restore",
        summary="Gives stretched bones their rest length back (the clip median of the child's offset), keeping "
                "each bone's direction.",
        function=fixes.bone_length_restore,
        parameters={
            "blend": (3, "Frames to blend in before and out after the span."),
            "tolerance": (0.005, "Length change (fraction of the rest length) left alone."),
        },
        checks=["bone_length_changes"],
        needs_nodes='bone labels such as "LeftArm > LeftForeArm" (the child is changed) or child joints',
        side_effects="Children of the bone move with it (a hand on a prop may drift).",
    ),
    FixDefinition(
        key="speed_clamp",
        label="Speed Clamp",
        summary="Slows the body's ground travel inside the span to the speed around it (direction and height "
                "kept). The distance removed is carried to the rest of the clip so nothing jumps back.",
        function=fixes.speed_clamp,
        parameters={
            "factor": (1.2, "Largest step as a multiple of the median step around the span."),
            "max_step": (None, "Largest ground step per frame in scene units (overrides factor)."),
            "carry": (True, "Shift every later frame by the removed distance (off: only the span changes, "
                            "which leaves a jump at its end)."),
        },
        checks=["excessive_speed"],
        needs_nodes="optional [body node]; defaults to the hips role",
        side_effects="The clip ends closer to where it started; feet planted after the span move with the body.",
    ),
    FixDefinition(
        key="airborne_arc",
        label="Airborne Arc",
        summary="Replaces the body height of a jump by a free fall under gravity between take-off and landing "
                "(the ground path is kept).",
        function=fixes.airborne_arc,
        parameters={
            "strength": (1.0, "0-1. How far to move toward the arc."),
            "gravity": (9.81, "Gravity in meters per second squared."),
            "max_apex": (0.6, "Highest plausible jump in meters above the take-off/landing line; longer hangs "
                              "are skipped (empty = no limit)."),
        },
        checks=["airborne_gravity"],
        needs_nodes="optional [body node]; defaults to the hips role",
        side_effects="Long hangs become high jumps (a 1 s jump peaks at 1.2 m); lower a float with ground_snap.",
    ),
    FixDefinition(
        key="leg_spread",
        label="Leg Spread",
        summary="Turns both legs outward until they stop passing through each other. swivel: the knees turn "
                "around the hip-to-ankle lines (feet stay exactly in place). abduct: the legs open at the hip "
                "(feet move out, held at one angle over the span so planted feet do not slide).",
        function=fixes.leg_spread,
        parameters={
            "mode": ("swivel", '"swivel" (knees knock, feet apart) or "abduct" (the feet cross too).'),
            "gap_ratio": (0.08, "Gap kept between the leg segments, as a fraction of leg length."),
            "max_angle": (35.0, "Largest turn in degrees."),
            "blend": (4, "Frames to blend in before and out after the span."),
            "smooth": (2, "Frames used to widen and smooth a per-frame angle."),
            "hold": (None, "Hold the largest angle over the span (default: on for abduct, off for swivel)."),
        },
        presets={"abduct": ({"mode": "abduct", "blend": 6}, "Open the legs at the hip (crossing feet)."),
                 "abduct_frames": ({"mode": "abduct", "hold": False},
                                   "Open the legs at the hip frame by frame (feet move with the angle).")},
        checks=["limb_intersection"],
        needs_nodes='leg pair labels such as "left thigh / right thigh" (pick the segments); needs leg roles',
        side_effects="swivel: knees point further out. abduct: feet move out (re-check foot_slide). Arms "
                     "passing through the torso are not handled.",
    ),
    FixDefinition(
        key="step_restore",
        label="Step Restore",
        summary="Removes rotation snaps. A joint that snaps to a new orientation and snaps back later gets the "
                "offset between the two snaps removed (the motion in between is kept); a snap that never "
                "comes back is eased over a few frames. Looks at the reported joints and their parents.",
        function=fixes.step_restore,
        parameters={
            "segment": ("pair", '"pair": find the snap that undoes the reported one (pops). "span": the reported '
                                'span is the wrong part, however long (limit checks such as forearm twist).'),
            "min_angle": (20.0, "Smallest snap in degrees (one frame)."),
            "step_factor": (5.0, "A snap must also be this many times the joint's usual step."),
            "max_seconds": (4.0, "Longest flipped segment: a snap back later than this is not paired."),
            "cancel_ratio": (0.35, "How closely the snap back must undo the first snap (fraction of its angle)."),
            "ease_frames": (4, "Frames on each side used to ease a snap that never comes back."),
            "ease_unpaired": (True, "Ease snaps that never come back (False leaves them alone)."),
            "parent_levels": (1, "Parents searched above each reported joint (a forearm flip moves the hand)."),
        },
        presets={"paired": ({"ease_unpaired": False}, "Only remove flipped segments, never ease single snaps."),
                 "span": ({"segment": "span"}, "The reported span is the flipped part (limit checks)."),
                 "long": ({"max_seconds": 10.0, "parent_levels": 2},
                          "Longer flipped segments, searching the whole arm or leg.")},
        checks=["rotation_pops", "twist_flip", "motion_hitches", "position_pops", "forearm_twist", "leg_twist",
                "wrist_bend"],
        needs_nodes="nodes (report offenders or role keys)",
        side_effects="The flipped segment keeps its motion but takes the orientation around it; if the segment "
                     "was the correct one and the rest is flipped, the wrong side is kept.",
    ),
    FixDefinition(
        key="twist_rebuild",
        label="Twist Rebuild",
        summary="Repairs a joint's roll around its bone, keeping its swing. \"align\": stretches rolled far from "
                "the clip's usual roll (a hand flipped by 180 degrees, even from the clip's first frame) are "
                "rolled back by their own offset. \"smooth\": a noisy roll (lost markers) is median-filtered "
                "and smoothed around the span. Repairs the lowest reported joint of each chain (the hand of "
                "a forearm).",
        function=fixes.twist_rebuild,
        parameters={
            "mode": ("align", '"align": roll flipped stretches back to the usual roll. "smooth": filter a noisy '
                              'roll around the span.'),
            "flip_angle": (90.0, "align: degrees from the clip's usual roll that count as flipped."),
            "median_radius": (4, "smooth: median filter half width in frames (removes flips that come back)."),
            "smooth_radius": (2, "smooth: Gaussian half width in frames applied after the median filter."),
            "margin": (6, "smooth: frames added on each side of the span."),
            "blend": (3, "smooth: frames used to ramp the change in and out."),
        },
        presets={"smooth": ({"mode": "smooth"}, "Filter a noisy roll (lost markers) around the span."),
                 "smooth_wide": ({"mode": "smooth", "median_radius": 7, "smooth_radius": 3, "margin": 12},
                                 "Longer noise: wider filters and margin.")},
        checks=["forearm_twist", "leg_twist", "twist_flip", "rotation_pops"],
        needs_nodes="nodes (report offenders or role keys); each node needs a parent bone to roll around",
        side_effects="align: the clip's usual roll is taken as correct; a joint flipped for most of the clip "
                     "keeps the flip. smooth: fast real wrist rolls inside the span are slowed down.",
    ),
    FixDefinition(
        key="joint_limit_cleanup",
        label="Neck, Head or Foot Cleanup",
        summary="Bridges short, extreme neck, head or ankle rotations using clean adjacent poses.",
        function=fixes.joint_limit_cleanup,
        checks=["head_turn", "leg_twist"],
        needs_nodes="optional mapped joints in the selected group",
        side_effects="Can soften deliberately exaggerated rotation.",
        parameters={"group": ("head", "head for neck and head, feet for ankles."),
                    "max_seconds": (1.0, "Maximum excursion duration to rebuild.")},
    ),
    FixDefinition(
        key="wrist_cleanup",
        label="Wrist Cleanup",
        summary="Bridges brief combined bend and roll excursions using local hand rotation.",
        function=fixes.wrist_cleanup,
        checks=["wrist_excursion"],
        needs_nodes="optional hand roles or paths, otherwise both hands",
        side_effects="Can soften intentional gestures involving large forearm rolls.",
        parameters={"max_seconds": (1.0, "Maximum excursion duration to rebuild.")},
    ),
    FixDefinition(
        key="glitch_cleanup",
        label="Glitch Cleanup",
        summary="Rebuilds frames where a joint jumps off its own motion curve and comes back (hand shakes, "
                "leftovers of repaired pops), even when no check flags them. Glitches close together are "
                "merged into regions and rebuilt with a smooth curve from the clean frames around them, "
                "keeping the speed at both ends. Without nodes, every joint with a skeleton role is cleaned.",
        function=fixes.glitch_cleanup,
        parameters={
            "min_angle": (15.0, "Degrees a frame must sit from the average of its neighbors to count as a glitch."),
            "factor": (6.0, "A glitch must also be this many times the joint's median distance."),
            "radius": (2, "Neighbors used on each side to measure a frame."),
            "merge_frames": (3, "Glitches at most this many frames apart are rebuilt as one region."),
            "padding": (2, "Frames added on each side of a region."),
            "max_seconds": (1.0, "Longest region rebuilt; longer ones are left alone (likely real motion)."),
            "passes": (2, "Detection passes (a pass catches glitches left at the edges of the last one)."),
        },
        presets={"strong": ({"min_angle": 10.0, "factor": 5.0, "merge_frames": 6, "padding": 3, "max_seconds": 2.0},
                            "Smaller glitches and bigger regions (also smooths sharp real impacts a little).")},
        checks=["rotation_pops", "twist_flip", "jitter"],
        needs_nodes="optional nodes; without them every joint with a skeleton role",
        side_effects="Very sharp real motion (a hand hitting something) can be softened, more so with strong.",
    ),
    FixDefinition(
        key="noise_filter",
        label="Noise Filter",
        summary="Low-pass filters the world orientations (and moving translations, such as the root's) of "
                "the joints with a zero-phase Butterworth filter, removing the fine shake that adds up along "
                "limbs (trembling hands and feet) without delaying the motion. Rotations are filtered as "
                "quaternions, so there are no Euler flips. Without nodes, every joint with a skeleton role.",
        function=fixes.noise_filter,
        parameters={
            "cutoff": (8.0, "Cutoff frequency in Hz: motion faster than this is removed (lower = smoother)."),
            "blend": (4, "Frames used to ramp the filter in and out at the span edges."),
            "translate": (True, "Also filter moving translations (the root)."),
            "space": ("world", "world: filter each joint's world orientation, so parent/child noise that cancels "
                               "is not split up (smooth hands and feet); local: filter local rotations."),
        },
        presets={"strong": ({"cutoff": 6.0}, "Smoother: removes more shake, softens fast motion more.")},
        checks=["jitter", "planted_foot_jitter"],
        needs_nodes="optional nodes; without them every joint with a skeleton role",
        side_effects="Fast real motion (impacts, snappy gestures) is softened; planted feet can slide a little "
                     "(the cleanup repairs foot slide it causes).",
    ),
]

LADDERS = {
    "planted_foot_drift": [
        ("foot_lock", "default", "Hold the reported marker over the affected stance."),
        ("foot_lock", "contact", "Use the full available stance for easing."),
        ("foot_lock", "still", "Choose the most stable marker sample."),
        ("support_lock", "compensate", "Allow a small pelvis correction with both feet constrained."),
        ("stance_cleanup", "default", "Separate steps before reducing stance drift (opt-in)."),
        ("stance_cleanup", "light", "Try a smaller stance correction (opt-in)."),
        ("stance_cleanup", "support", "Include brief hover corrections (opt-in)."),
    ],
    "loss_of_support": [
        ("weight_transfer", "roll", "Release through the next observed swing."),
        ("support_lock", "default", "Keep the supporting marker grounded."),
        ("weight_transfer", "default", "Extend the outgoing support until landing."),
        ("weight_transfer", "landing", "Ease into the outgoing foot's landing position."),
        ("support_lock", "still", "Use the most stable contact position."),
        ("support_lock", "compensate", "Move the pelvis within reach limits."),
    ],
    "vertical_body_motion": [
        ("pelvis_stabilize", "default", "Preview a bounded vertical correction with both legs solved."),
    ],
    "foot_slide": [
        ("foot_lock", "default", "First try: pin the planted foot over the reported span. If the take also "
                                 "flickers, add contact_settle steps on the flicker spans in the same patch."),
        ("foot_lock", "contact", "Slide left at the span edges: lock the whole contact (often best on idles)."),
        ("hips_follow", "default", "Locks add flicker, or the whole body drifts: move the body instead."),
        ("foot_lock", "still", "The foot still drifts: pin where it is most still."),
    ],
    "planted_foot_jitter": [
        ("foot_lock", "planted", "Hold the foot (height too) over the whole contact."),
        ("span_smooth", "light", "Jitter remains: smooth the foot and ankle lightly."),
    ],
    "contact_flicker": [
        ("contact_settle", "default", "First try: make the toggling foot clearly down or up."),
        ("contact_settle", "long", "Flicker or sliding remains at the span edges: blend longer."),
        ("ground_snap", "default", "Feet hover and dip around the floor: settle the body on the floor."),
        ("foot_lock", "planted", "One foot toggles: hold it down over the whole contact."),
    ],
    "ground_penetration": [
        ("foot_floor_clamp", "default", "One foot sinks: lift only that foot."),
        ("foot_lock", "contact", "The sinking foot also slides: pin it (add min_height)."),
        ("ground_snap", "raise", "Both feet sink: lift the body."),
    ],
    "below_ground": [
        ("ground_snap", "raise", "The body sinks: lift it."),
        ("foot_floor_clamp", "default", "Only a foot goes under: lift just that foot."),
    ],
    "floating": [
        ("ground_snap", "lower", "The body floats: lower it."),
        ("ground_snap", "gentle", "Try a softer descent if full grounding disrupts contacts."),
    ],
    "position_pops": [
        ("spike_clamp", "source", "Find the node that really jumps (often a parent of the reported nodes) and "
                                  "cap it."),
        ("span_bridge", "source", "Still popping: replace the few frames on that node."),
        ("spike_clamp", "both", "Cap the jump on the reported nodes."),
    ],
    "motion_hitches": [
        ("span_bridge", "both", "Bridge the hitch frame on the limb above the joint (thigh, knee, foot)."),
        ("step_restore", "default", "A joint above snaps and holds: remove the flipped segment."),
        ("span_smooth", "hitch", "Several hitches close together, or the bridge leaves a bump."),
    ],
    "rotation_pops": [
        ("step_restore", "default", "A joint snaps, holds, and snaps back: remove the flipped segment."),
        ("spike_clamp", "default", "Cap the jump, keep the motion."),
        ("spike_clamp", "source", "The reported node does not jump itself: cap the parent that does."),
        ("span_bridge", "default", "Still popping: replace the few frames."),
        ("span_smooth", "strong", "Several pops close together."),
        ("twist_rebuild", "smooth", "A hand or foot rolls back and forth (lost markers): filter its roll."),
    ],
    "invalid_values": [
        ("channel_restore", "invalid", "Replace the NaN/infinite values on the node that produces them."),
        ("span_bridge", "both", "Replace the broken frames."),
    ],
    "scale_changes": [
        ("channel_restore", "default", "Put the scale back to its rest value on the node that changes it."),
    ],
    "bone_length_changes": [
        ("bone_length_restore", "default", "Give the stretched bone its rest length back."),
    ],
    "excessive_speed": [
        ("speed_clamp", "default", "Slow the body to the speed around the span (carried to the end)."),
    ],
    "airborne_gravity": [
        ("airborne_arc", "default", "Make the jump fall under gravity."),
        ("ground_snap", "lower", "Not a real jump (the feet keep walking): put the body back on the floor."),
    ],
    "limb_intersection": [
        ("leg_spread", "default", "Swing the knees outward so the legs stop passing through each other."),
        ("leg_spread", "abduct", "The feet cross too: open the legs at the hip (one angle over the span)."),
        ("leg_spread", "abduct_frames", "Open the legs frame by frame."),
    ],
    "jitter": [
        ("span_smooth", "light", "Small jitter."),
        ("span_smooth", "adaptive", "Jitter in slow parts, accents must stay."),
        ("span_smooth", "strong", "Heavy jitter."),
    ],
    "knee_hyperextension": [
        ("limit_clamp", "knee_keep_foot", "Flip the knee forward while the foot stays where it is."),
        ("limit_clamp", "knee", "Bend the knee back to just under straight (the foot moves; add foot_lock)."),
        ("span_bridge", "partial", "No hinge learned or the clamp looks stiff."),
    ],
    "elbow_hyperextension": [
        ("limit_clamp", "elbow", "Bend the elbow back under the limit (set limit to the check threshold)."),
        ("span_bridge", "partial", "No hinge learned or the clamp looks stiff."),
    ],
    "knee_side_bend": [
        ("limit_clamp", "knee_side", "Bring the knee back into its hinge plane."),
        ("span_bridge", "partial", "No hinge learned."),
    ],
    "elbow_side_bend": [
        ("limit_clamp", "elbow_side", "Bring the elbow back into its hinge plane."),
        ("span_bridge", "partial", "No hinge learned."),
    ],
    "wrist_bend": [("span_bridge", "partial", "Pull the wrist toward the pose around the span.")],
    "forearm_twist": [
        ("twist_rebuild", "default", "The hand sits flipped for a stretch (even from the first frame): roll it "
                                     "back to the clip's usual roll."),
        ("step_restore", "span", "The forearm or hand snapped into the over-twisted part: remove that snap's offset."),
        ("span_bridge", "partial", "Pull the twist toward the pose around the span."),
    ],
    "head_turn": [("span_bridge", "partial", "Pull the head toward the pose around the span.")],
    "leg_twist": [
        ("twist_rebuild", "default", "The foot sits flipped for a stretch: roll it back to the clip's usual roll."),
        ("span_bridge", "partial", "Pull the shin roll toward the pose around the span."),
    ],
    "spine_twist": [("span_bridge", "partial", "Pull the chest toward the pose around the span.")],
    "twist_flip": [
        ("step_restore", "default", "The forearm or hand flips and later flips back: remove the flipped segment."),
        ("twist_rebuild", "smooth", "The roll is noisy (lost markers), not one flip: filter the roll."),
        ("span_bridge", "default", "Replace the flipping frames with a slerp (shortest path)."),
        ("span_bridge", "eased", "The bridge edges pop: fade it in and out."),
    ],
}

NOT_PATCHABLE = {
    "frozen_motion": "Missing motion cannot be patched in.",
    "t_pose": "Trim or regenerate instead.",
    "balance": "Whole-body balance needs a new generation.",
    "gait_asymmetry": "Whole-gait problem; regenerate.",
}


def list_fixes():
    """Lists every fix.

    Returns:
        list: FixDefinition objects.
    """
    return list(FIXES)


def get_fix(fix_key):
    """Gets a fix by key.

    Args:
        fix_key (str): Fix key.

    Returns:
        FixDefinition: Definition.

    Raises:
        KeyError: When the key is unknown.
    """
    for definition in FIXES:
        if definition.key == str(fix_key).strip().lower():
            return definition
    raise KeyError(f'Unknown fix "{fix_key}". Known fixes: {", ".join(item.key for item in FIXES)}.')


def get_rung_key(fix_key, preset_name=""):
    """Builds the "fix/preset" key used to track what was tried.

    Args:
        fix_key (str): Fix key.
        preset_name (str): Preset name (empty = default).

    Returns:
        str: Key such as "foot_lock/contact".
    """
    return f"{str(fix_key).strip().lower()}/{str(preset_name or DEFAULT_PRESET).strip().lower()}"


def get_ladder(check_key):
    """Gets the fallback order of fixes for a check.

    Args:
        check_key (str): Check key such as "foot_slide".

    Returns:
        list: {"fix", "preset", "key", "when"} dictionaries, first to try first.
    """
    return [{"fix": fix_key, "preset": preset_name, "key": get_rung_key(fix_key, preset_name), "when": when}
            for fix_key, preset_name, when in LADDERS.get(check_key, [])]


def suggest_fixes(check_key):
    """Lists the fixes meant for a check, in ladder order.

    Args:
        check_key (str): Check key.

    Returns:
        list: Fix keys without duplicates. Empty when the check should be regenerated instead.
    """
    keys = []
    for rung in get_ladder(check_key):
        if rung["fix"] not in keys:
            keys.append(rung["fix"])
    return keys


def next_rungs(check_key, failed_keys):
    """Lists the ladder rungs of a check that were not tried without success yet.

    Args:
        check_key (str): Check key.
        failed_keys (list): Rung keys ("fix/preset") that did not help.

    Returns:
        list: Remaining rungs in order.
    """
    failed = set(str(key).lower() for key in failed_keys or [])
    return [rung for rung in get_ladder(check_key) if rung["key"] not in failed]


def describe_fixes():
    """Builds a plain-text overview of every fix, its presets, and the per-check ladders.

    Returns:
        str: Multi-line description.
    """
    lines = ["Fixes:"]
    for definition in FIXES:
        lines.append(f"  {definition.key}: {definition.summary}")
        lines.append(f"    nodes: {definition.needs_nodes}")
        for name, (default, description) in definition.parameters.items():
            lines.append(f"    {name} (default {default!r}): {description}")
        for name, (params, description) in definition.presets.items():
            if name != DEFAULT_PRESET:
                lines.append(f"    preset {name} {params}: {description}")
        lines.append(f"    watch: {definition.side_effects}")
    lines.append("Try in this order (fix/preset), moving on when a rung does not help:")
    for check_key in sorted(set(LADDERS) | set(NOT_PATCHABLE)):
        rungs = get_ladder(check_key)
        if rungs:
            lines.append(f"  {check_key}: " + " -> ".join(rung["key"] for rung in rungs) + " -> regenerate")
        else:
            lines.append(f"  {check_key}: regenerate ({NOT_PATCHABLE[check_key]})")
    return "\n".join(lines)
