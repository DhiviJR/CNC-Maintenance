from django.core.management.base import BaseCommand
from maintenance.models import FailureCategory, FailureSubCategory


class Command(BaseCommand):
    help = "Seeds Mechanical, Electrical, and Hydraulic failure categories and CNC sub-categories for Minda."

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Seeding Categories & Sub-Categories..."))

        categories = [
            (
                "MECHANICAL",
                "Mechanical",
                "Mechanical machine components including spindle bearings, ball screws, guide rails, chucks, belts, ATC, and turrets."
            ),
            (
                "ELECTRICAL",
                "Electrical",
                "Electrical and electronics systems including servo drives, motors, inverters, sensors, relays, power supplies, and CNC controller I/O."
            ),
            (
                "HYDRAULIC",
                "Hydraulic",
                "Hydraulic circuits and power pack including pumps, solenoid valves, cylinders, oil filtration, hoses, pressure switches, and chillers."
            ),
        ]

        cat_objs = {}
        for code, name, desc in categories:
            cat, created = FailureCategory.objects.get_or_create(
                code=code,
                defaults={"name": name, "description": desc, "is_active": True}
            )
            if not created:
                cat.name = name
                cat.description = desc
                cat.is_active = True
                cat.save()
            cat_objs[code] = cat
            self.stdout.write(self.style.SUCCESS(f"Category ready: {name} ({code})"))

        sub_categories = [
            # 1. MECHANICAL
            ("MECHANICAL", "MECH-01", "Spindle Bearing Noise / Overheating", "Abnormal noise, vibration, or high temperature on spindle bearings."),
            ("MECHANICAL", "MECH-02", "Ball Screw Backlash / Wear", "Excessive axial play, backlash error, or worn ball screw assembly."),
            ("MECHANICAL", "MECH-03", "Linear Guide Rail Jam / Damage", "LM guide block damaged, ball cage broken, or rail scored."),
            ("MECHANICAL", "MECH-04", "Chuck / Collet Clamping Failure", "Hydraulic chuck jaws not clamping/unclamping or insufficient grip force."),
            ("MECHANICAL", "MECH-05", "Tool Changer (ATC) Jam / Tool Drop", "Automatic tool changer arm stuck, pocket jammed, or tool release failure."),
            ("MECHANICAL", "MECH-06", "Turret Alignment / Indexing Fault", "Live tooling turret not indexing, misaligned, or coupling damaged."),
            ("MECHANICAL", "MECH-07", "Drive Belt Loose / Slip / Damaged", "Spindle/motor timing belt worn out, slipping, or broken."),
            ("MECHANICAL", "MECH-08", "Tailstock Quill Jamming / Movement Failure", "Hydraulic tailstock quill not extending/retracting or stuck."),
            ("MECHANICAL", "MECH-09", "Slideway Way-Lube Blockage", "Central lubrication dosing valve blocked, slideways running dry."),
            ("MECHANICAL", "MECH-10", "Chip Conveyor Jam / Overload", "Chip conveyor belt jammed by coiled metal chips or torque limiter tripped."),

            # 2. ELECTRICAL
            ("ELECTRICAL", "ELEC-01", "Servo Motor / Drive Overload Alarm", "Axis servo drive alarm, overcurrent, or thermal overload."),
            ("ELECTRICAL", "ELEC-02", "Spindle Drive Inverter Fault", "Spindle drive amplifier fault code or braking unit failure."),
            ("ELECTRICAL", "ELEC-03", "Proximity Sensor / Limit Switch Defect", "Overtravel limit switch or part clamping proximity switch failed."),
            ("ELECTRICAL", "ELEC-04", "Relay / Contactor Coil Tripped / Burnt", "Main line contactor or relay burnt or auxiliary contact worn."),
            ("ELECTRICAL", "ELEC-05", "24V SMPS Power Supply / Fuse Blown", "24V DC auxiliary power supply voltage dropped or line fuse blown."),
            ("ELECTRICAL", "ELEC-06", "CNC Controller I/O Communication Error", "Communication bus timeout between CNC controller and I/O modules."),
            ("ELECTRICAL", "ELEC-07", "Encoder Feedback / Cable Broken", "Absolute pulse coder disconnection or broken flexible encoder cable."),
            ("ELECTRICAL", "ELEC-08", "Emergency Stop / Safety Interlock Open", "E-Stop circuit open, door interlock switch damaged or disconnected."),
            ("ELECTRICAL", "ELEC-09", "Cabinet Cooling Fan / Heat Exchanger Trip", "Electrical cabinet cooling fan failure leading to internal overheating."),
            ("ELECTRICAL", "ELEC-10", "Control Panel Push Button / Lamp Defect", "Cycle start, reset button, or feed hold switch worn out or defective."),

            # 3. HYDRAULIC
            ("HYDRAULIC", "HYD-01", "Hydraulic Pump Failure / Low System Pressure", "Vane/gear pump worn, unable to build set system pressure (35 bar)."),
            ("HYDRAULIC", "HYD-02", "Solenoid Directional Valve Sticking / Jam", "Directional valve spool stuck due to contamination or coil burnt."),
            ("HYDRAULIC", "HYD-03", "Chuck / Tailstock Cylinder Internal Leakage", "Piston seals leaking, chuck pressure drops during heavy cutting."),
            ("HYDRAULIC", "HYD-04", "Oil Filter Clogged / High Backpressure", "Suction or return line filter clogged, bypass indicator triggered."),
            ("HYDRAULIC", "HYD-05", "High Pressure Hose Burst / Pipe Leak", "Hydraulic hose cracked, crimping failed, or ferrule fitting leaking."),
            ("HYDRAULIC", "HYD-06", "Pressure Relief / Reducing Valve Fault", "Main pressure relief valve spring broken or seat damaged."),
            ("HYDRAULIC", "HYD-07", "Oil Cooler / Chiller High Temperature", "Hydraulic oil temperature exceeding 55°C, chiller fan/compressor issue."),
            ("HYDRAULIC", "HYD-08", "Low Hydraulic Oil Level in Reservoir", "Oil level below minimum sight glass line in power pack."),
            ("HYDRAULIC", "HYD-09", "Accumulator Nitrogen Pressure Loss", "Hydraulic accumulator bladder leaked or low pre-charge pressure."),
            ("HYDRAULIC", "HYD-10", "Pressure Switch / Transmitter Fault", "Pressure digital switch not closing contact or faulty feedback."),
        ]

        count = 0
        for cat_code, sub_code, name, desc in sub_categories:
            sub, created = FailureSubCategory.objects.get_or_create(
                sub_category_code=sub_code,
                defaults={"category": cat_objs[cat_code], "name": name, "description": desc, "is_active": True}
            )
            if not created:
                sub.category = cat_objs[cat_code]
                sub.name = name
                sub.description = desc
                sub.is_active = True
                sub.save()
            count += 1

        self.stdout.write(self.style.SUCCESS(f"Successfully seeded {len(categories)} categories and {count} sub-categories!"))
