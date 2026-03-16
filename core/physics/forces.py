"""
core/physics/forces.py
Builds the list of applicable physical forces based on detected scene.
Each force becomes a baseline that AnomalyChecker tests against.
"""

import logging
logger = logging.getLogger(__name__)


# Physical constants
GRAVITY_MS2         = 9.81    # m/s² at Earth's surface
AIR_DENSITY_KGM3    = 1.225   # kg/m³ at sea level, 15°C
HUMAN_TERMINAL_MS   = 56.0    # m/s (~200 km/h) for spread-eagle position
CAR_AVG_MASS_KG     = 1400    # kg — average passenger car
SHADOW_TOLERANCE_DEG = 5.0    # max degrees of variance between shadow angles


class ForceMapper:
    """
    Takes a scene description from SceneDetector and returns a list of
    applicable forces with their expected baseline values.

    These baselines are what AnomalyChecker compares observed motion against.
    """

    def build(self, scene: dict) -> list[dict]:
        """
        Returns all forces applicable to this scene.

        Args:
            scene: output from SceneDetector.detect()

        Returns:
            List of force dicts — each has name, value, unit, applies_to,
            and optional plausible_range for trajectory/angle checks.
        """
        objects = scene.get("objects", [])
        forces = []

        # Gravity applies to everything, always
        forces.append({
            "name":        "gravity",
            "value":       GRAVITY_MS2,
            "unit":        "m/s²",
            "applies_to":  "all objects",
            "description": "All unsupported objects must accelerate downward at 9.81 m/s²",
            "fall_angle":  {"expected": 90, "plausible_range": [15, 90]},
        })

        # Air resistance applies to any object in motion
        forces.append({
            "name":        "air_resistance",
            "value":       AIR_DENSITY_KGM3,
            "unit":        "kg/m³",
            "applies_to":  "moving objects",
            "description": "Drag increases with velocity squared at ground-level air density",
            "terminal_velocity": {
                "human": HUMAN_TERMINAL_MS,
            },
        })

        # Light and shadow geometry applies when there is visible lighting
        if scene.get("lighting") in ("daytime", "artificial"):
            forces.append({
                "name":        "light_shadow_geometry",
                "value":       SHADOW_TOLERANCE_DEG,
                "unit":        "degrees",
                "applies_to":  "all objects with shadows",
                "description": "All shadows must share one light source direction — max variance ±5°",
            })

        # Inertia and momentum for rigid objects
        if any(o in objects for o in ["car", "truck", "motorcycle", "bicycle"]):
            forces.append({
                "name":        "inertia_momentum",
                "value":       CAR_AVG_MASS_KG,
                "unit":        "kg",
                "applies_to":  "rigid vehicles",
                "description": "Heavier objects require greater force to accelerate or stop",
                "min_stop_distance_m": {
                    "at_60kmh":  25,
                    "at_100kmh": 70,
                    "at_120kmh": 90,
                },
            })

        # Fluid dynamics for liquids
        if "liquid" in objects or "bottle" in objects or "cup" in objects:
            forces.append({
                "name":        "fluid_dynamics",
                "value":       None,
                "unit":        None,
                "applies_to":  "liquids",
                "description": "Liquid flows downward under gravity. Upward flow requires visible pressure source.",
                "flow_direction": "downward",
            })

        # Projectile motion for thrown or falling objects
        if any(o in objects for o in ["ball", "person", "bird"]):
            forces.append({
                "name":        "projectile_motion",
                "value":       GRAVITY_MS2,
                "unit":        "m/s²",
                "applies_to":  "thrown or falling objects",
                "description": "Trajectory must follow a parabolic arc under gravity and drag",
                "plausible_angles": [15, 90],
            })

        logger.info(f"Built {len(forces)} force baselines for scene")
        return forces
