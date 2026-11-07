import time
from django.core.management.base import BaseCommand
from maintenance.models import CNCMachine, CNCProductionData
from maintenance.focas.collector import TelemetryCollector
from maintenance.focas.focas_client import FanucFocasClient
from maintenance.focas.simulator import CNCSimulator


class Command(BaseCommand):
    help = "Poll CNC machines via FANUC FOCAS or run in simulation mode."

    def add_arguments(self, parser):
        parser.add_argument('--interval', type=int, default=5, help="Polling interval in seconds")
        parser.add_argument('--simulate', action='store_true', help="Run in simulation mode")
        parser.add_argument('--machine', type=str, default=None, help="Specific machine code to poll")

    def handle(self, *args, **options):
        interval = options['interval']
        simulate = options['simulate']
        machine_code = options['machine']

        self.stdout.write(self.style.SUCCESS("=" * 65))
        self.stdout.write(self.style.SUCCESS("CNC Telemetry Collector Started"))
        self.stdout.write(self.style.SUCCESS(f"Mode: {'SIMULATION' if simulate else 'LIVE FANUC FOCAS'}"))
        self.stdout.write(self.style.SUCCESS(f"Polling Interval: {interval} seconds"))
        self.stdout.write(self.style.SUCCESS("Press Ctrl+C to terminate"))
        self.stdout.write(self.style.SUCCESS("=" * 65))

        simulators = {}

        try:
            while True:
                query = CNCMachine.objects.filter(is_active=True)
                if machine_code:
                    query = query.filter(machine_code=machine_code)

                machines = list(query)
                if not machines:
                    self.stdout.write(self.style.WARNING("No active CNC machines found."))
                    time.sleep(interval)
                    continue

                for m in machines:
                    if simulate:
                        if m.machine_code not in simulators:
                            simulators[m.machine_code] = CNCSimulator(m.machine_code, m.current_status if m.current_status in CNCSimulator.PRESETS else 'RUNNING')
                        sim = simulators[m.machine_code]
                        data = sim.get_telemetry()
                        TelemetryCollector.process_machine_telemetry(m, data)
                        self.stdout.write(f"[{m.machine_code}] Simulated State: {data['derived_status']} ({data['status_text']})")
                    else:
                        success, res = TelemetryCollector.poll_focas_machine(m)
                        if success:
                            raw = res.get('raw', {})
                            self.stdout.write(self.style.SUCCESS(
                                f"[{m.machine_code}] FOCAS Read OK: {res['derived_status']} | Mode: {res['aut_mode_name']} | Run: {res['run_status_name']} | Motion: {res['motion_status_name']} (aut={raw.get('aut')}, run={raw.get('run')}, motion={raw.get('motion')}, emg={raw.get('emergency')}, alm={raw.get('alarm')})"
                            ))
                            production_data = CNCProductionData.objects.filter(machine=m).first()
                            if production_data:
                                production_values = [
                                    ('Current program number', production_data.current_program_number),
                                    ('Main program number', production_data.main_program_number),
                                    ('Current program name', production_data.current_program_name),
                                    ('Current program block', production_data.current_program_block),
                                    ('Sequence number', production_data.sequence_number),
                                    ('Part counter', production_data.part_counter),
                                    ('Required part quantity', production_data.required_part_quantity),
                                    ('Completed quantity', production_data.completed_quantity),
                                    ('Remaining quantity', production_data.remaining_quantity),
                                    ('Cycle start time', production_data.cycle_start_time),
                                    ('Cycle end time', production_data.cycle_end_time),
                                    ('Cycle time (seconds)', production_data.cycle_time_seconds),
                                    ('Total machining time (seconds)', production_data.total_machining_time_seconds),
                                    ('Automatic operation time (seconds)', production_data.automatic_operation_time_seconds),
                                    ('Power-on time (seconds)', production_data.power_on_time_seconds),
                                    ('Cutting time (seconds)', production_data.cutting_time_seconds),
                                    ('Active tool number', production_data.active_tool_number),
                                ]
                                self.stdout.write("  Production Data:")
                                for label, value in production_values:
                                    display_value = value if value is not None and value != '' else 'Not available'
                                    self.stdout.write(f"    {label}: {display_value}")
                                if production_data.last_error:
                                    self.stdout.write(self.style.WARNING(f"    Read notes: {production_data.last_error}"))
                            else:
                                self.stdout.write(self.style.WARNING(
                                    "  Production Data: no snapshot yet; verify the database migration and machine macro settings."
                                ))
                        else:
                            self.stdout.write(self.style.ERROR(f"[{m.machine_code}] FOCAS Read Failed: {res}"))

                time.sleep(interval)

        except KeyboardInterrupt:
            self.stdout.write(self.style.NOTICE("\nStopping telemetry polling collector..."))
