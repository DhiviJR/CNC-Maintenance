from datetime import timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone

from maintenance.models import (
    ProductionLine,
    CNCMachine,
    FailureCategory,
    FailureSubCategory,
    SparePart,
    BreakdownTicket,
    TicketSpareUsage
)


class Command(BaseCommand):
    help = "Seed master data for Minda: Lines, CNC machines, Categories, Sub-categories, Spares, and sample tickets."

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("=== Seeding Master Data for Minda ==="))

        # ----------------------------------------------------------------------
        # 1. Users
        # ----------------------------------------------------------------------
        self.stdout.write("1. Creating Users...")
        users = [
            ("admin", "admin@factory.com", "myadmin", True, True),
            ("Maintenance", "maint@factory.com", "mymaintenance", True, False),
            ("Developer", "dev@factory.com", "mydeveloper", True, True),
            ("tech_ramesh", "ramesh@factory.com", "tech123", False, False),
            ("tech_suresh", "suresh@factory.com", "tech123", False, False),
        ]
        for uname, email, pwd, is_staff, is_super in users:
            u, created = User.objects.get_or_create(username=uname, defaults={"email": email, "is_staff": is_staff, "is_superuser": is_super})
            u.set_password(pwd)
            u.is_active = True
            u.save()

        # ----------------------------------------------------------------------
        # 2. Production Lines
        # ----------------------------------------------------------------------
        self.stdout.write("2. Creating Production Lines...")
        lines_data = [
            ("LINE-01", "Machining Line 1 (Turning & Lathes)", "Shop Floor Bay A", "High volume shaft turning and facing line"),
            ("LINE-02", "Machining Line 2 (VMC & Milling)", "Shop Floor Bay B", "Multi-axis vertical machining center prismatics line"),
            ("LINE-03", "Machining Line 3 (Finishing & Grinding)", "Shop Floor Bay C", "High-precision bore finishing and cylindrical grinding line"),
        ]
        line_objs = {}
        for code, name, loc, desc in lines_data:
            l, _ = ProductionLine.objects.get_or_create(
                line_code=code,
                defaults={"name": name, "location": loc, "description": desc, "is_active": True}
            )
            line_objs[code] = l

        # ----------------------------------------------------------------------
        # 3. CNC Machines Fleet
        # ----------------------------------------------------------------------
        self.stdout.write("3. Creating CNC Machines...")
        machines_data = [
            ("CNC-01", "Ace Micromatic Super Jobber 500", "SJ-500", "FANUC 0i-TF", "192.168.1.101", "Shop Floor Bay A-1", "LINE-01", 3),
            ("CNC-02", "BFW Dhruva VMC 600", "VMC-600", "FANUC 0i-MF", "192.168.1.102", "Shop Floor Bay B-1", "LINE-02", 3),
            ("CNC-03", "Mazak Quick Turn 250", "QT-250", "FANUC 31i", "192.168.1.103", "Shop Floor Bay A-2", "LINE-01", 6),
            ("CNC-04", "Doosan DNM 4500 VMC", "DNM-4500", "FANUC 0i-MF Plus", "192.168.1.104", "Shop Floor Bay B-2", "LINE-02", 3),
            ("CNC-05", "Lokesh Machines TL-20 Lathe", "TL-20", "FANUC 0i-TF", "192.168.1.105", "Shop Floor Bay A-3", "LINE-01", 3),
            ("CNC-06", "Makino Slim3n High Speed VMC", "SLIM-3N", "FANUC Professional 6", "192.168.1.106", "Shop Floor Bay C-1", "LINE-03", 6),
        ]
        machine_objs = {}
        for mcode, mname, model, ctrl, ip, loc, lcode, srv_freq in machines_data:
            line_obj = line_objs[lcode]
            m, created = CNCMachine.objects.get_or_create(
                machine_code=mcode,
                defaults={
                    "name": mname,
                    "model_number": model,
                    "controller_type": ctrl,
                    "ip_address": ip,
                    "location": loc,
                    "production_line": line_obj,
                    "line_name": line_obj.name,
                    "service_frequency": srv_freq,
                    "last_service_date": timezone.now().date() - timedelta(days=45),
                    "is_active": True,
                }
            )
            machine_objs[mcode] = m

        # ----------------------------------------------------------------------
        # 4. Failure Categories & Sub-Categories (Mechanical, Electrical, Hydraulic)
        # ----------------------------------------------------------------------
        self.stdout.write("4. Creating Categories & Sub-Categories...")
        categories = [
            ("MECHANICAL", "Mechanical", "Mechanical machine components including bearings, ball screws, guide rails, chucks, belts, and ATC."),
            ("ELECTRICAL", "Electrical", "Electrical systems including servo drives, motors, inverters, sensors, relays, power supplies, and cabling."),
            ("HYDRAULIC", "Hydraulic", "Hydraulic circuits including pumps, valves, cylinders, oil filtration, hoses, and pressure regulators."),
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

        sub_categories = [
            # Mechanical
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

            # Electrical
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

            # Hydraulic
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
        sub_objs = {}
        for cat_code, sub_code, sname, desc in sub_categories:
            sub, created = FailureSubCategory.objects.get_or_create(
                sub_category_code=sub_code,
                defaults={"category": cat_objs[cat_code], "name": sname, "description": desc, "is_active": True}
            )
            sub_objs[sub_code] = sub

        # ----------------------------------------------------------------------
        # 5. Master Spare Parts Catalog
        # ----------------------------------------------------------------------
        self.stdout.write("5. Creating Master Spare Parts...")
        spares_data = [
            ("BRG-7014C", "Angular Contact Spindle Bearing 7014C", "MECHANICAL", "70x110x20mm High Precision P4", "PCS", Decimal("18500.00"), 4),
            ("BRG-6205", "Deep Groove Ball Bearing 6205-2RS", "MECHANICAL", "25x52x15mm Sealed", "PCS", Decimal("650.00"), 20),
            ("BELT-TIM-500", "Spindle Timing Belt 500-5M-25", "MECHANICAL", "High torque neoprene reinforced", "PCS", Decimal("1450.00"), 8),
            ("JAW-HYD-CHK", "Hard Reversible Chuck Jaws Set 8-inch", "MECHANICAL", "1.5mm x 60 deg serration set of 3", "SETS", Decimal("4200.00"), 6),
            ("ATC-CLP-01", "ATC Tool Gripper Clamping Fingers", "MECHANICAL", "BT-40 Spring steel gripper finger set", "SETS", Decimal("3800.00"), 5),
            ("WIPER-LM-35", "LM Guide Way Wiper Seals 35mm", "MECHANICAL", "Heavy duty double lip wiper kit", "SETS", Decimal("850.00"), 15),

            ("SNS-PROX-12", "Inductive Proximity Sensor M12 PNP NO", "ELECTRICAL", "Omron E2E-X4MD1 12-24V DC", "PCS", Decimal("1450.00"), 15),
            ("SNS-PROX-18", "Inductive Proximity Sensor M18 PNP NO", "ELECTRICAL", "Omron E2E-X8MD1 12-24V DC", "PCS", Decimal("1850.00"), 10),
            ("RLY-OMR-24V", "Omron Plug-in Relay 24V DC 2C/O", "ELECTRICAL", "MY2N-D2 with LED indicator", "PCS", Decimal("380.00"), 25),
            ("CNT-SCH-24V", "Schneider Contactor 24V DC 18A", "ELECTRICAL", "TeSys D LC1D18BD 3-Pole", "PCS", Decimal("2100.00"), 6),
            ("PWR-SMP-24V", "24V DC 10A DIN-Rail SMPS Power Supply", "ELECTRICAL", "Mean Well NDR-240-24 Industrial", "PCS", Decimal("3600.00"), 5),
            ("CAB-FAN-120", "Electrical Cabinet Cooling Fan 120mm", "ELECTRICAL", "Sunon 120x120x38mm 230V AC", "PCS", Decimal("1250.00"), 8),
            ("BTN-ESTOP-01", "Push-Turn Emergency Stop Button", "ELECTRICAL", "Schneider XB4BS542 40mm Mushroom", "PCS", Decimal("850.00"), 8),

            ("VAL-SOL-24V", "Directional Solenoid Valve 4WE6 24V DC", "HYDRAULIC", "Rexroth 4WE6D6X/EG24N9K4", "PCS", Decimal("7800.00"), 4),
            ("VAL-REL-HYD", "Direct Operated Pressure Relief Valve", "HYDRAULIC", "Yuken DBDS-10K1X/315 Max 315bar", "PCS", Decimal("5400.00"), 3),
            ("SEAL-CHK-50", "Chuck Cylinder Piston Seal Kit 50mm", "HYDRAULIC", "Polyurethane high-pressure seal pack", "SETS", Decimal("2200.00"), 8),
            ("FLT-HYD-RET", "Hydraulic Return Line Oil Filter 10 Micron", "HYDRAULIC", "Spin-on cartridge MP Filtri", "PCS", Decimal("1650.00"), 12),
            ("HOS-HYD-04", "1/2-inch 2-Wire Braided Hydraulic Hose 1.5m", "HYDRAULIC", "SAE 100 R2AT 215bar with BSP fittings", "PCS", Decimal("1150.00"), 10),
            ("OIL-HYD-68", "Servo System 68 Anti-Wear Hydraulic Oil", "HYDRAULIC", "ISO VG 68 DIN 51524 Part 2", "LTRS", Decimal("240.00"), 200),
        ]
        part_objs = {}
        for pcode, pname, pcat, pspec, puom, pprice, pstock in spares_data:
            sp, _ = SparePart.objects.get_or_create(
                part_code=pcode,
                defaults={
                    "part_name": pname,
                    "category": pcat,
                    "specification": pspec,
                    "unit_of_measure": puom,
                    "unit_price": pprice,
                    "stock_quantity": pstock,
                    "reorder_level": 5,
                    "is_active": True,
                }
            )
            part_objs[pcode] = sp

        # ----------------------------------------------------------------------
        # 6. Sample Breakdown Tickets (for immediate rich testing)
        # ----------------------------------------------------------------------
        self.stdout.write("6. Creating Sample Breakdown Tickets...")
        now = timezone.now()
        tech_maint = User.objects.filter(username="Maintenance").first() or User.objects.first()

        sample_tickets = [
            # 1. Resolved Mechanical breakdown on CNC-01
            {
                "machine": machine_objs["CNC-01"],
                "shift": "Shift A",
                "sub_cat": sub_objs["MECH-07"],
                "alarm_time": now - timedelta(days=5, hours=4),
                "scan_time": now - timedelta(days=5, hours=3, minutes=50),
                "diagnosed_time": now - timedelta(days=5, hours=3, minutes=45),
                "resolve_time": now - timedelta(days=5, hours=2),
                "status": "RESOLVED",
                "symptoms": "Spindle motor slipping under heavy roughing cut. High pitch squealing noise.",
                "resolution": "Replaced worn spindle timing belt, adjusted belt tensioner, and verified spindle runout at 3000 RPM.",
                "spares": [("BELT-TIM-500", 1)],
            },
            # 2. Resolved Hydraulic breakdown on CNC-03
            {
                "machine": machine_objs["CNC-03"],
                "shift": "Shift B",
                "sub_cat": sub_objs["HYD-03"],
                "alarm_time": now - timedelta(days=3, hours=6),
                "scan_time": now - timedelta(days=3, hours=5, minutes=55),
                "diagnosed_time": now - timedelta(days=3, hours=5, minutes=50),
                "resolve_time": now - timedelta(days=3, hours=4),
                "status": "RESOLVED",
                "symptoms": "Chuck clamping pressure dropping during turning. Oil leaking from rear rotary hydraulic cylinder.",
                "resolution": "Dismantled rear cylinder, replaced worn piston seal kit and O-rings. Pressure holds steady at 28 bar.",
                "spares": [("SEAL-CHK-50", 1), ("OIL-HYD-68", 10)],
            },
            # 3. Resolved Electrical breakdown on CNC-04
            {
                "machine": machine_objs["CNC-04"],
                "shift": "Shift A",
                "sub_cat": sub_objs["ELEC-03"],
                "alarm_time": now - timedelta(days=2, hours=3),
                "scan_time": now - timedelta(days=2, hours=2, minutes=50),
                "diagnosed_time": now - timedelta(days=2, hours=2, minutes=45),
                "resolve_time": now - timedelta(days=2, hours=1, minutes=30),
                "status": "RESOLVED",
                "symptoms": "Tool unclamping proximity switch not detecting chuck state. Cycle start interlocked.",
                "resolution": "Replaced defective M12 proximity sensor and readjusted sensing gap to 1.5mm.",
                "spares": [("SNS-PROX-12", 1)],
            },
            # 4. Currently In-Progress breakdown on CNC-02 (Requires maintenance attention)
            {
                "machine": machine_objs["CNC-02"],
                "shift": "Shift A",
                "sub_cat": sub_objs["ELEC-01"],
                "alarm_time": now - timedelta(hours=2, minutes=15),
                "scan_time": now - timedelta(hours=2, minutes=5),
                "diagnosed_time": now - timedelta(hours=2),
                "resolve_time": None,
                "status": "UNDER_REPAIR",
                "symptoms": "Z-Axis servo drive alarm 414: High current detection on heavy drilling cycle.",
                "resolution": "",
                "spares": [],
            },
        ]

        for sdata in sample_tickets:
            t = BreakdownTicket.objects.create(
                machine=sdata["machine"],
                shift=sdata["shift"],
                failure_sub_category=sdata["sub_cat"],
                alarm_time=sdata["alarm_time"],
                scan_time=sdata["scan_time"],
                diagnosed_time=sdata["diagnosed_time"],
                resolve_time=sdata["resolve_time"],
                status=sdata["status"],
                technician=tech_maint,
                symptom_notes=sdata["symptoms"],
                resolution_notes=sdata["resolution"],
                trigger_source="MANUAL",
            )
            for part_code, qty in sdata["spares"]:
                sp = part_objs[part_code]
                TicketSpareUsage.objects.create(
                    ticket=t,
                    spare_part=sp,
                    quantity=Decimal(str(qty)),
                    unit_price_at_use=sp.unit_price,
                    notes="Maintenance test replacement"
                )
            t.update_spares_total()
            t.recalculate_durations()
            t.save()

        self.stdout.write(self.style.SUCCESS("=== Master Data Seeding Completed Successfully! ==="))
