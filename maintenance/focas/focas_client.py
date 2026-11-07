import os
import sys
import ctypes
from ctypes import c_ushort, c_short, c_long, c_char_p, POINTER, byref, Structure


DEFAULT_FOCAS_PATH = r"C:\Users\LENOVO\Downloads\fanuc-cnc-api-main\fanuc-cnc-api-main"


##############################################################################
# Class Name : ODBPRO
#
# Parameters : None.
#
# Note       : Holds the current and main FANUC program numbers.
##############################################################################
class ODBPRO(Structure):
    _fields_ = [('dummy', c_short), ('data', c_short), ('mdata', c_short)]


##############################################################################
# Class Name : ODBM
#
# Parameters : None.
#
# Note       : Holds one FANUC macro variable value and its decimal places.
##############################################################################
class ODBM(Structure):
    _fields_ = [('datano', c_short), ('dummy', c_short), ('mcr_val', c_long), ('dec_val', c_short)]


class ODBST(Structure):
    """
    FANUC FOCAS CNC status structure.
    Exact mapping for Series 15i/16i/18i/21i/0i/30i/31i/32i controllers.
    """
    _fields_ = [
        ("dummy", c_short),      # dummy
        ("tmmode", c_short),     # T/M mode (0:T series, 1:M series)
        ("aut", c_short),        # Selected automatic mode
        ("run", c_short),        # Running status (0:STOP, 1:HOLD, 2:STaRT, 3:MSTR, 4:RESTART)
        ("motion", c_short),     # Axis, dwell status (0:Stop, 1:Motion, 2:Dwell)
        ("mstb", c_short),       # M, S, T, B status (0:Inactive, 1:Executing)
        ("emergency", c_short),  # Emergency stop status (0:Normal, 1:Emergency)
        ("alarm", c_short),      # Alarm status (0:Normal, 1:Alarm active)
        ("edit", c_short),       # Editing status
    ]


class FanucFocasClient:
    """
    Python wrapper around FANUC FOCAS Ethernet API library (Fwlib64.dll).
    """

    def __init__(self, ip="192.168.1.101", port=8193, timeout=10, focas_path=None):
        self.ip = ip
        self.port = int(port)
        self.timeout = int(timeout)
        self.focas_path = focas_path or os.environ.get("FOCAS_PATH", DEFAULT_FOCAS_PATH)
        self.handle = c_ushort(0)
        self.is_connected = False
        self.fwlib = None
        self._init_library()

    def _init_library(self):
        """Loads Fwlib64.dll and binds argument types."""
        dll_file = os.path.join(self.focas_path, "Fwlib64.dll")
        if not os.path.exists(dll_file):
            raise FileNotFoundError(f"Fwlib64.dll not found at: {dll_file}")

        try:
            # Set directory so dependent dlls (fwlib32, etc.) can be loaded
            ctypes.windll.kernel32.SetDllDirectoryW(self.focas_path)
            self.fwlib = ctypes.WinDLL(dll_file)

            # Bind cnc_allclibhndl3
            self.fwlib.cnc_allclibhndl3.argtypes = [c_char_p, c_ushort, c_long, POINTER(c_ushort)]
            self.fwlib.cnc_allclibhndl3.restype = c_short

            # Bind cnc_freelibhndl
            self.fwlib.cnc_freelibhndl.argtypes = [c_ushort]
            self.fwlib.cnc_freelibhndl.restype = c_short

            # Bind cnc_statinfo
            self.fwlib.cnc_statinfo.argtypes = [c_ushort, POINTER(ODBST)]
            self.fwlib.cnc_statinfo.restype = c_short

        except Exception as e:
            raise RuntimeError(f"Failed to load FANUC FOCAS library: {e}")

    def connect(self):
        """
        Connects to the FANUC CNC controller via Ethernet.
        Returns (success: bool, error_code_or_handle)
        """
        if self.is_connected:
            return True, self.handle.value

        handle_var = c_ushort()
        ret = self.fwlib.cnc_allclibhndl3(
            self.ip.encode("ascii"),
            self.port,
            self.timeout,
            byref(handle_var)
        )

        if ret == 0:
            self.handle = handle_var
            self.is_connected = True
            return True, self.handle.value
        else:
            self.is_connected = False
            return False, ret

    def read_status(self):
        """
        Calls cnc_statinfo to query current machine execution flags.
        Returns (success: bool, ODBST or error_code)
        """
        if not self.is_connected:
            connected, err = self.connect()
            if not connected:
                return False, f"Connection failed (FOCAS code: {err})"

        stat = ODBST()
        ret = self.fwlib.cnc_statinfo(self.handle, byref(stat))

        if ret == 0:
            return True, stat
        else:
            # Check if connection dropped
            if ret in [-16, -8]:  # Socket error or invalid handle
                self.disconnect()
            return False, ret

    ##############################################################################
    # Function Name : read_production_data
    #
    # Parameters    : machine - CNC machine settings with its macro addresses.
    #
    # Note          : Reads available program, sequence, and configured macro data.
    ##############################################################################
    def read_production_data(self, machine):
        if not self.is_connected:
            connected, error = self.connect()
            if not connected:
                return False, {'error': f"FOCAS connection failed: {error}"}

        result = {
            'current_program_number': None,
            'main_program_number': None,
            'current_program_name': None,
            'sequence_number': None,
            'current_program_block': None,
            'part_counter': None,
            'required_part_quantity': None,
            'cycle_time_seconds': None,
            'active_tool_number': None,
            'total_machining_time_seconds': None,
            'automatic_operation_time_seconds': None,
            'power_on_time_seconds': None,
            'cutting_time_seconds': None,
        }
        errors = []

        try:
            program = ODBPRO()
            read_program = self.fwlib.cnc_rdprgnum
            read_program.argtypes = [c_ushort, POINTER(ODBPRO)]
            read_program.restype = c_short
            code = read_program(self.handle, byref(program))
            if code == 0:
                result['current_program_number'] = f"O{int(program.data):04d}"
                result['main_program_number'] = f"O{int(program.mdata):04d}"
            else:
                errors.append(f"Program number: FOCAS code {code}")
        except Exception as error:
            errors.append(f"Program number: {error}")

        try:
            sequence = c_long()
            read_sequence = self.fwlib.cnc_rdseqnum
            read_sequence.argtypes = [c_ushort, POINTER(c_long)]
            read_sequence.restype = c_short
            code = read_sequence(self.handle, byref(sequence))
            if code == 0:
                result['sequence_number'] = int(sequence.value)
                result['current_program_block'] = f"N{int(sequence.value)}"
            else:
                errors.append(f"Program sequence: FOCAS code {code}")
        except Exception as error:
            errors.append(f"Program sequence: {error}")

        try:
            read_name = getattr(self.fwlib, 'cnc_exeprgname')
            read_name.argtypes = [c_ushort, POINTER(c_short), c_char_p]
            read_name.restype = c_short
            name_buffer = ctypes.create_string_buffer(256)
            name_length = c_short(len(name_buffer))
            code = read_name(self.handle, byref(name_length), name_buffer)
            if code == 0:
                program_name = name_buffer.value.decode('utf-8', errors='replace').strip()
                result['current_program_name'] = program_name
            else:
                errors.append(f"Program name: FOCAS code {code}")
        except Exception as error:
            errors.append(f"Program name: {error}")

        ##############################################################################
        # Function Name : read_macro
        #
        # Parameters    : configured_number - Machine macro variable number.
        #                 result_key - Production value name to update.
        #                 prefix - Optional label added to the value.
        #
        # Note          : Reads one configured numeric macro variable.
        ##############################################################################
        def read_macro(configured_number, result_key, prefix=''):
            if not configured_number:
                errors.append(f"{result_key.replace('_', ' ').title()}: macro number not configured")
                return
            try:
                macro = ODBM()
                read_value = self.fwlib.cnc_rdmacro
                read_value.argtypes = [c_ushort, c_short, c_short, POINTER(ODBM)]
                read_value.restype = c_short
                code = read_value(self.handle, int(configured_number), 10, byref(macro))
                if code != 0:
                    errors.append(f"Macro #{configured_number}: FOCAS code {code}")
                    return
                value = float(macro.mcr_val) / (10 ** int(macro.dec_val))
                if result_key in ['part_counter', 'required_part_quantity']:
                    value = max(0, int(round(value)))
                elif result_key.endswith('_seconds'):
                    value = max(0, int(round(value)))
                if prefix == 'T':
                    result[result_key] = f"T{int(value):02d}"
                else:
                    result[result_key] = value
            except Exception as error:
                errors.append(f"Macro #{configured_number}: {error}")

        read_macro(machine.part_counter_macro_number, 'part_counter')
        read_macro(machine.required_quantity_macro_number, 'required_part_quantity')
        read_macro(machine.cycle_time_macro_number, 'cycle_time_seconds')
        read_macro(machine.active_tool_macro_number, 'active_tool_number', 'T')
        read_macro(machine.total_machining_time_macro_number, 'total_machining_time_seconds')
        read_macro(machine.automatic_operation_time_macro_number, 'automatic_operation_time_seconds')
        read_macro(machine.power_on_time_macro_number, 'power_on_time_seconds')
        read_macro(machine.cutting_time_macro_number, 'cutting_time_seconds')

        result['errors'] = errors
        return True, result

    def disconnect(self):
        """Releases the FOCAS library handle."""
        if self.is_connected and self.handle.value != 0:
            try:
                self.fwlib.cnc_freelibhndl(self.handle)
            except Exception:
                pass
            self.is_connected = False
            self.handle = c_ushort(0)
            return True
        return False
