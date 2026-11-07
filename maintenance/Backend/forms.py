from django import forms
from maintenance.models import CNCMachine, ProductionLine


##############################################################################
# Class Name : MachineForm
#
# Parameters : None.
#
# Note : Provides editable CNC machine details for the machine page.
##############################################################################
class MachineForm(forms.ModelForm):
    production_line = forms.ModelChoiceField(
        queryset=ProductionLine.objects.filter(is_active=True),
        required=False,
        label='Line',
    )

    ##############################################################################
    # Class Name : Meta
    #
    # Parameters : None.
    #
    # Note : Selects the machine fields shown in the edit form.
    ##############################################################################
    class Meta:
        model = CNCMachine
        fields = (
            'production_line',
            'service_frequency',
            'last_service_date',
            'name',
            'model_number',
            'controller_type',
            'purchase_date',
            'part_counter_macro_number',
            'required_quantity_macro_number',
            'active_tool_macro_number',
            'cycle_time_macro_number',
            'total_machining_time_macro_number',
            'automatic_operation_time_macro_number',
            'power_on_time_macro_number',
            'cutting_time_macro_number',
            'ip_address',
            'port',
            'timeout',
            'location',
            'is_active',
        )
        widgets = {
            'last_service_date': forms.DateInput(attrs={'type': 'date'}),
            'purchase_date': forms.DateInput(attrs={'type': 'date'}),
        }


##############################################################################
# Class Name : ProductionSimulationForm
#
# Parameters : None.
#
# Note       : Validates sample production values for demo CNC machines.
##############################################################################
class ProductionSimulationForm(forms.Form):
    machine = forms.ModelChoiceField(
        queryset=CNCMachine.objects.filter(is_active=True).order_by('machine_code'),
        label='Simulator CNC Machine',
        widget=forms.HiddenInput(),
    )
    current_program_number = forms.CharField(max_length=30, required=False, label='Current Program Number')
    main_program_number = forms.CharField(max_length=30, required=False, label='Main Program Number')
    current_program_name = forms.CharField(max_length=160, required=False, label='Current Program Name')
    current_program_block = forms.CharField(max_length=80, required=False, label='Current Program Block')
    sequence_number = forms.IntegerField(required=False, min_value=0, label='Sequence Number')
    part_counter = forms.IntegerField(required=False, min_value=0, label='Part Counter')
    required_part_quantity = forms.IntegerField(required=False, min_value=0, label='Required Part Quantity')
    completed_quantity = forms.IntegerField(required=False, min_value=0, label='Completed Quantity')
    remaining_quantity = forms.IntegerField(required=False, min_value=0, label='Remaining Quantity')
    cycle_start_time = forms.DateTimeField(
        required=False,
        input_formats=['%Y-%m-%dT%H:%M', '%Y-%m-%dT%H:%M:%S'],
        widget=forms.DateTimeInput(format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local'}),
        label='Cycle Start Time',
    )
    cycle_end_time = forms.DateTimeField(
        required=False,
        input_formats=['%Y-%m-%dT%H:%M', '%Y-%m-%dT%H:%M:%S'],
        widget=forms.DateTimeInput(format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local'}),
        label='Cycle End Time',
    )
    cycle_time_seconds = forms.IntegerField(required=False, min_value=0, label='Cycle Time (seconds)')
    total_machining_time_seconds = forms.IntegerField(required=False, min_value=0, label='Total Machining Time (seconds)')
    automatic_operation_time_seconds = forms.IntegerField(required=False, min_value=0, label='Automatic Operation Time (seconds)')
    power_on_time_seconds = forms.IntegerField(required=False, min_value=0, label='Power ON Time (seconds)')
    cutting_time_seconds = forms.IntegerField(required=False, min_value=0, label='Cutting Time (seconds)')
    active_tool_number = forms.CharField(max_length=30, required=False, label='Active Tool Number')
