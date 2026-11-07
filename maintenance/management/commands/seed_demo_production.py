from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from maintenance.models import CNCMachine, CNCProductionData, MachineStateLog, ProductionLine


##############################################################################
# Class Name : Command
#
# Parameters : None.
#
# Note       : Creates clearly named demo machines and production history.
##############################################################################
class Command(BaseCommand):
    help = "Create safe DEMO-CNC machines, production snapshots, and 24 hours of state history."

    ##############################################################################
    # Function Name : handle
    #
    # Parameters    : args - Positional command arguments.
    #                 options - Named command options.
    #
    # Note          : Seeds or refreshes demo-only dashboard data without changing real machines.
    ##############################################################################
    def handle(self, *args, **options):
        demo_line, _ = ProductionLine.objects.get_or_create(
            line_code='DEMO-LINE',
            defaults={
                'name': 'Demo Production Line',
                'location': 'Dashboard Sample Data',
                'description': 'Synthetic line for the production dashboard demonstration.',
                'is_active': True,
            },
        )

        now = timezone.now()
        machines_data = [
            {
                'code': 'DEMO-CNC-01', 'name': 'Demo VMC Alpha', 'status': 'RUNNING',
                'program': 'O0001', 'program_name': 'Component_123', 'sequence': 120,
                'counter': 1250, 'target': 1500, 'cycle': 45, 'tool': 'T05',
                'timers': (42800, 39600, 52100, 28400),
            },
            {
                'code': 'DEMO-CNC-02', 'name': 'Demo VMC Beta', 'status': 'RUNNING',
                'program': 'O0002', 'program_name': 'Housing_Finish', 'sequence': 245,
                'counter': 830, 'target': 1000, 'cycle': 62, 'tool': 'T03',
                'timers': (38500, 35400, 48900, 24100),
            },
            {
                'code': 'DEMO-CNC-03', 'name': 'Demo Turning Center', 'status': 'IDLE',
                'program': 'O0012', 'program_name': 'Shaft_Rough', 'sequence': 88,
                'counter': 640, 'target': 800, 'cycle': 58, 'tool': 'T08',
                'timers': (31200, 27800, 44100, 19300),
            },
            {
                'code': 'DEMO-CNC-04', 'name': 'Demo 5-Axis Mill', 'status': 'ALARM',
                'program': 'O0105', 'program_name': 'Impeller_Blade', 'sequence': 410,
                'counter': 440, 'target': 600, 'cycle': 94, 'tool': 'T12',
                'timers': (26500, 23100, 39200, 15700),
            },
            {
                'code': 'DEMO-CNC-05', 'name': 'Demo Horizontal Mill', 'status': 'OFFLINE',
                'program': 'O0020', 'program_name': 'Gear_Case', 'sequence': 64,
                'counter': 95, 'target': 500, 'cycle': 73, 'tool': 'T02',
                'timers': (18900, 16000, 32000, 9800),
            },
        ]

        state_patterns = [
            ['RUNNING', 'RUNNING', 'RUNNING', 'IDLE', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'IDLE', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'DOWN', 'IDLE', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'IDLE', 'RUNNING', 'RUNNING', 'RUNNING'],
            ['IDLE', 'IDLE', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'IDLE', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'IDLE', 'IDLE', 'RUNNING', 'RUNNING', 'RUNNING', 'DOWN', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING'],
            ['RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'OFFLINE', 'OFFLINE', 'RUNNING', 'RUNNING', 'RUNNING', 'IDLE', 'IDLE', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'IDLE', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'IDLE'],
            ['IDLE', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'DOWN', 'DOWN', 'IDLE', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'IDLE', 'RUNNING', 'DOWN', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'DOWN'],
            ['OFFLINE', 'OFFLINE', 'OFFLINE', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'IDLE', 'RUNNING', 'RUNNING', 'RUNNING', 'OFFLINE', 'OFFLINE', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'RUNNING', 'IDLE', 'RUNNING', 'RUNNING', 'RUNNING', 'OFFLINE', 'OFFLINE'],
        ]

        demo_machines = []
        for index, item in enumerate(machines_data):
            machine, _ = CNCMachine.objects.get_or_create(
                machine_code=item['code'],
                defaults={
                    'name': item['name'],
                    'model_number': 'DEMO',
                    'controller_type': 'Demo Controller',
                    'ip_address': f"192.0.2.{101 + index}",
                    'port': 8193,
                    'location': 'Dashboard Sample Data',
                    'production_line': demo_line,
                    'current_status': item['status'],
                    'is_active': True,
                },
            )
            machine.name = item['name']
            machine.production_line = demo_line
            machine.line_name = demo_line.name
            machine.current_status = item['status']
            machine.is_active = True
            machine.last_polled_at = now
            machine.save()

            completed = item['counter']
            CNCProductionData.objects.update_or_create(
                machine=machine,
                defaults={
                    'current_program_number': item['program'],
                    'main_program_number': item['program'],
                    'current_program_name': item['program_name'],
                    'current_program_block': f"N{item['sequence']}",
                    'sequence_number': item['sequence'],
                    'part_counter': item['counter'],
                    'required_part_quantity': item['target'],
                    'completed_quantity': completed,
                    'remaining_quantity': max(0, item['target'] - completed),
                    'cycle_start_time': now - timedelta(minutes=19 + index),
                    'cycle_end_time': None if item['status'] == 'RUNNING' else now - timedelta(minutes=4 + index),
                    'cycle_time_seconds': item['cycle'],
                    'total_machining_time_seconds': item['timers'][0],
                    'automatic_operation_time_seconds': item['timers'][1],
                    'power_on_time_seconds': item['timers'][2],
                    'cutting_time_seconds': item['timers'][3],
                    'active_tool_number': item['tool'],
                    'last_error': '',
                },
            )

            MachineStateLog.objects.filter(machine=machine).delete()
            first_hour = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
            pattern = state_patterns[index]
            for hour_index, state in enumerate(pattern):
                start_time = first_hour + timedelta(hours=hour_index)
                end_time = start_time + timedelta(hours=1)
                if hour_index == len(pattern) - 1:
                    end_time = None
                MachineStateLog.objects.create(
                    machine=machine,
                    state='ALARM' if state == 'DOWN' else state,
                    start_time=start_time,
                    end_time=end_time,
                    duration_seconds=int(((end_time or now) - start_time).total_seconds()),
                )
            demo_machines.append(machine)

        self.stdout.write(self.style.SUCCESS(
            f"Seeded production snapshots and 24-hour state patterns for {len(demo_machines)} demo CNC machines."
        ))
        self.stdout.write("Filter the dashboard by Demo Production Line to view the sample data.")
