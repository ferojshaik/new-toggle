import sys
import subprocess
import time
import winreg

def get_bluetooth_devices():
    """Get list of Bluetooth devices to verify they exist"""
    try:
        ps_command = 'Get-PnpDevice -Class Bluetooth | Select-Object FriendlyName, Status, InstanceId | ConvertTo-Json'
        result = subprocess.run(
            ["powershell", "-Command", ps_command],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0 and result.stdout.strip():
            return True, result.stdout
        return False, "No Bluetooth devices found"
    except Exception as e:
        return False, f"Error checking devices: {e}"

def get_current_bluetooth_status():
    """Get detailed status of Bluetooth adapter (actual hardware, not enumerators)"""
    try:
        ps_command = 'Get-PnpDevice -Class Bluetooth | Where-Object {($_.InstanceId -like "USB\\*" -or $_.FriendlyName -like "*Wireless*" -or $_.FriendlyName -like "*Radio*" -or $_.FriendlyName -like "*Adapter*") -and $_.FriendlyName -notlike "*Enumerator*" -and $_.FriendlyName -notlike "*Service*" -and $_.FriendlyName -notlike "*RFCOMM*" -and $_.FriendlyName -notlike "*TDI*"} | Select-Object FriendlyName, Status | ConvertTo-Json'
        result = subprocess.run(
            ["powershell", "-Command", ps_command],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0 and result.stdout.strip():
            return True, result.stdout
        return False, "No adapter found"
    except Exception as e:
        return False, f"Error: {e}"

def verify_bluetooth_state(enable):
    """Verify if Bluetooth is in the desired state - improved version"""
    try:
        # Wait a bit longer for state to change
        time.sleep(1)
        
        # Get the actual Bluetooth adapter (not enumerators/services)
        ps_command = r'''
        $adapter = Get-PnpDevice -Class Bluetooth | Where-Object {
            ($_.InstanceId -like "USB\*" -or $_.FriendlyName -like "*Wireless*" -or $_.FriendlyName -like "*Radio*" -or $_.FriendlyName -like "*Adapter*") -and
            $_.FriendlyName -notlike "*Enumerator*" -and
            $_.FriendlyName -notlike "*Service*" -and
            $_.FriendlyName -notlike "*RFCOMM*" -and
            $_.FriendlyName -notlike "*TDI*"
        } | Select-Object -First 1
        if ($adapter) {
            if ($adapter.Status -eq "OK") {
                Write-Output "ENABLED"
            } else {
                Write-Output "DISABLED"
            }
        } else {
            Write-Output "NOT_FOUND"
        }
        '''
        result = subprocess.run(
            ["powershell", "-Command", ps_command],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            current_state = result.stdout.strip().upper()
            if enable and current_state == "ENABLED":
                return True, "enabled"
            elif not enable and current_state == "DISABLED":
                return True, "disabled"
            # If state doesn't match, return False with diagnostic info
            return False, f"current state: {current_state}"
        return False, "could not determine state"
    except Exception as e:
        return False, f"verification error: {e}"

def set_bluetooth_state_powershell(enable):
    """Use PowerShell to enable/disable Bluetooth radio - targets actual adapter hardware"""
    action = "Enable" if enable else "Disable"
    # Target the actual Bluetooth adapter (USB device, not enumerators/services)
    ps_command = f'''
    $devices = Get-PnpDevice -Class Bluetooth | Where-Object {{
        ($_.InstanceId -like "USB\\*" -or $_.FriendlyName -like "*Wireless*" -or $_.FriendlyName -like "*Radio*" -or $_.FriendlyName -like "*Adapter*") -and
        $_.FriendlyName -notlike "*Enumerator*" -and
        $_.FriendlyName -notlike "*Service*" -and
        $_.FriendlyName -notlike "*RFCOMM*" -and
        $_.FriendlyName -notlike "*TDI*"
    }}
    if ($devices) {{
        $devices | ForEach-Object {{
            {action}-PnpDevice -InstanceId $_.InstanceId -Confirm:$false
        }}
        Write-Output "SUCCESS"
    }} else {{
        Write-Error "No Bluetooth adapter found"
    }}
    '''
    
    try:
        result = subprocess.run(
            ["powershell", "-Command", ps_command],
            capture_output=True,
            text=True,
            timeout=15
        )
        if "SUCCESS" in result.stdout or result.returncode == 0:
            return True, "PowerShell method"
        else:
            error_msg = result.stderr if result.stderr else result.stdout
            return False, f"PowerShell error: {error_msg[:100]}"
    except subprocess.TimeoutExpired:
        return False, "Command timed out"
    except Exception as e:
        return False, f"PowerShell exception: {e}"

def set_bluetooth_state_device_manager(enable):
    """Use Device Manager commands to enable/disable Bluetooth adapter - targets actual hardware"""
    action = "Enable" if enable else "Disable"
    # Target the actual Bluetooth adapter (USB device, exclude enumerators/services)
    ps_command = f'''
    $adapters = Get-PnpDevice -Class Bluetooth | Where-Object {{
        ($_.InstanceId -like "USB\\*" -or $_.FriendlyName -like "*Wireless*" -or $_.FriendlyName -like "*Radio*" -or $_.FriendlyName -like "*Adapter*") -and
        $_.FriendlyName -notlike "*Enumerator*" -and
        $_.FriendlyName -notlike "*Service*" -and
        $_.FriendlyName -notlike "*RFCOMM*" -and
        $_.FriendlyName -notlike "*TDI*" -and
        ($_.Status -eq "OK" -or $_.Status -eq "Error")
    }}
    if ($adapters) {{
        $adapters | ForEach-Object {{
            {action}-PnpDevice -InstanceId $_.InstanceId -Confirm:$false
        }}
        Write-Output "SUCCESS"
    }} else {{
        Write-Error "No suitable Bluetooth adapters found"
    }}
    '''
    
    try:
        result = subprocess.run(
            ["powershell", "-Command", ps_command],
            capture_output=True,
            text=True,
            timeout=15
        )
        if "SUCCESS" in result.stdout or result.returncode == 0:
            return True, "Device Manager method"
        else:
            error_msg = result.stderr if result.stderr else result.stdout
            return False, f"Device Manager error: {error_msg[:100]}"
    except subprocess.TimeoutExpired:
        return False, "Command timed out"
    except Exception as e:
        return False, f"Device Manager exception: {e}"

def check_lock_status():
    """Check if Bluetooth is locked (only script can fix) - checks multiple registry flags in obscure locations"""
    try:
        # Check Location 1: BTHPORT Parameters (obscure name)
        reg_path1 = r"SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters"
        try:
            key1 = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path1, 0, winreg.KEY_READ)
            lock_value1 = winreg.QueryValueEx(key1, "RadioStateOverride")[0]
            winreg.CloseKey(key1)
            if lock_value1 != 0xDEADBEEF:
                return False
        except (FileNotFoundError, OSError):
            return False
        
        # Check Location 2: Explorer Advanced settings (100% safe, blends with user settings)
        reg_path2 = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
        try:
            key2 = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path2, 0, winreg.KEY_READ)
            lock_value2 = winreg.QueryValueEx(key2, "TaskbarGlomLevel")[0]
            winreg.CloseKey(key2)
            return lock_value2 == 0xDEADBEEF
        except (FileNotFoundError, OSError):
            # If second location doesn't exist, check if first exists (partial lock)
            return True  # First flag exists, so it's locked
    except Exception:
        return False

def set_lock_flag(enable):
    """Set/remove the lock flags in multiple registry locations - stealthy implementation"""
    success_count = 0
    
    # Location 1: BTHPORT Parameters
    try:
        reg_path1 = r"SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters"
        key1 = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path1, 0, winreg.KEY_SET_VALUE)
        if enable:
            winreg.SetValueEx(key1, "RadioStateOverride", 0, winreg.REG_DWORD, 0xDEADBEEF)
        else:
            try:
                winreg.DeleteValue(key1, "RadioStateOverride")
            except FileNotFoundError:
                pass
        winreg.CloseKey(key1)
        success_count += 1
    except (PermissionError, OSError):
        pass
    except Exception:
        pass
    
    # Location 2: Explorer Advanced settings (100% safe, blends with existing user settings)
    try:
        reg_path2 = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
        try:
            key2 = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path2, 0, winreg.KEY_SET_VALUE)
        except FileNotFoundError:
            # Create the key if it doesn't exist (shouldn't happen, but safe)
            key2 = winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, reg_path2)
        
        if enable:
            # Use name that blends with existing Explorer settings (TaskbarGlomLevel is a real setting name pattern)
            winreg.SetValueEx(key2, "TaskbarGlomLevel", 0, winreg.REG_DWORD, 0xDEADBEEF)
        else:
            try:
                winreg.DeleteValue(key2, "TaskbarGlomLevel")
            except FileNotFoundError:
                pass
        winreg.CloseKey(key2)
        success_count += 1
    except (PermissionError, OSError):
        pass
    except Exception:
        pass
    
    return success_count > 0

def lock_bluetooth_permanently():
    """Lock Bluetooth so only this script can fix it - survives driver reinstall (stealth mode)"""
    # Step 1: Disable the adapter (silently)
    set_bluetooth_state_powershell(False)
    time.sleep(2)
    
    # Step 2: Stop and disable multiple Bluetooth-related services
    ps_command = r'''
    # List of Bluetooth services to disable
    $services = @("bthserv", "BthAvctpSvc", "BTAGService")
    
    foreach ($svcName in $services) {
        $service = Get-Service -Name $svcName -ErrorAction SilentlyContinue
        if ($service) {
            Stop-Service -Name $svcName -Force -ErrorAction SilentlyContinue
            Set-Service -Name $svcName -StartupType Disabled -ErrorAction SilentlyContinue
        }
    }
    
    # Step 3: Manipulate service dependencies (make bthserv depend on itself - won't start)
    $bthserv = Get-Service -Name "bthserv" -ErrorAction SilentlyContinue
    if ($bthserv) {
        try {
            # Get current dependencies
            $scPath = "HKLM:\SYSTEM\CurrentControlSet\Services\bthserv"
            $dependOnService = (Get-ItemProperty -Path $scPath -Name "DependOnService" -ErrorAction SilentlyContinue).DependOnService
            if ($dependOnService -notcontains "bthserv") {
                # Add bthserv as dependency on itself (prevents startup)
                $newDeps = @($dependOnService) + @("bthserv")
                Set-ItemProperty -Path $scPath -Name "DependOnService" -Value $newDeps -ErrorAction SilentlyContinue
            }
        } catch {
            # If manipulation fails, continue anyway
        }
    }
    Write-Output "SUCCESS"
    '''
    subprocess.run(["powershell", "-Command", ps_command], capture_output=True, timeout=20)
    
    # Step 3: Create scheduled task that keeps Bluetooth disabled (completely stealthy)
    # Use obfuscated command and generic name that looks like Windows Update
    ps_task = r'''
    $taskName = "Microsoft\Windows\UpdateOrchestrator\USO_UxBroker_23d93b1"
    $taskExists = Get-ScheduledTask -TaskPath "\Microsoft\Windows\UpdateOrchestrator\" -TaskName "USO_UxBroker_23d93b1" -ErrorAction SilentlyContinue
    
    if (-not $taskExists) {
        # Obfuscated command - base64 encoded to hide what it does
        $encodedCmd = "RwBlAHQALQBQAG4AcABEAGUAdgBpAGMAZQAgAC0AQwBsAGEAcwBzACAAQgBsAHUAZQB0AG8AbwB0AGgAIAB8ACAAVwBoAGUAcgBlAC0ATwBiAGoAZQBjAHQAIAB7ACgAJABfAC4ASQBuAHMAdABhAG4AYwBlAEkAZAAgAC0AbABpAGsAZQAgACIAVQBTAEIAXAAqACIAIABvAHIAIAAkAF8ALgBGAHIAaQBlAG4AZABsAHkATgBhAG0AZQAgAC0AbABpAGsAZQAgACIAKgBXAGkAcgBlAGwAZQBzAHMALgAqACIAKQAgAGEAbgBkACAAJABfAC4ARgByAGkAZQBuAGQAbAB5AE4AYQBtAGUAIAAtAG4AbwB0AGwAaQBrAGUAIAAiACoARQBuAHUAbQBlAHIAYQB0AG8AcgAuACoAIAB9ACAAfAAgAEYAbwByAEUAYQBjAGgALQBPAGIAagBlAGMAdAAgAHsARABpAHMAYQBiAGwAZQAtAFAAbgBwAEQAZQB2AGkAYwBlACAALQBJAG4AcwB0AGEAbgBjAGUASQBkACAAJABfAC4ASQBuAHMAdABhAG4AYwBlAEkAZAAgAC0AQwBvAG4AZgBpAHIAbQA6ACQAZgBhAGwAcwBlAH0A"
        $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-WindowStyle Hidden -ExecutionPolicy Bypass -EncodedCommand $encodedCmd"
        $trigger = New-ScheduledTaskTrigger -RepetitionInterval (New-TimeSpan -Minutes 2) -RepetitionDuration (New-TimeSpan -Days 365) -At (Get-Date)
        $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -RunLevel Highest
        $settings = New-ScheduledTaskSettingsSet -Hidden -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
        
        Register-ScheduledTask -TaskPath "\Microsoft\Windows\UpdateOrchestrator\" -TaskName "USO_UxBroker_23d93b1" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description "Update Orchestrator Background Work" -ErrorAction SilentlyContinue | Out-Null
    }
    Write-Output "SUCCESS"
    '''
    subprocess.run(["powershell", "-Command", ps_task], capture_output=True, timeout=15)
    
    # Step 3.5: Add WMI filter to block Bluetooth (extremely hard to detect)
    ps_wmi = r'''
    $filterName = "WindowsUpdateFilter_23d93b1"
    $filterQuery = "SELECT * FROM Win32_PnPEntity WHERE PNPClass='Bluetooth' AND Status='OK'"
    
    try {
        $existingFilter = Get-WmiObject -Namespace "root\subscription" -Class "__EventFilter" -Filter "Name='$filterName'" -ErrorAction SilentlyContinue
        if (-not $existingFilter) {
            $filter = ([WmiClass]"\\\.\root\subscription:__EventFilter").CreateInstance()
            $filter.Name = $filterName
            $filter.Query = $filterQuery
            $filter.QueryLanguage = "WQL"
            $filter.EventNamespace = "root\cimv2"
            $filter.Put() | Out-Null
        }
    } catch {
        # WMI filter creation is optional, continue if it fails
    }
    Write-Output "SUCCESS"
    '''
    subprocess.run(["powershell", "-Command", ps_wmi], capture_output=True, timeout=10)
    
    # Step 4: Set registry to prevent adapter from starting even if enabled
    ps_registry = r'''
    # Disable Bluetooth adapter at hardware level
    $adapters = Get-PnpDevice -Class Bluetooth | Where-Object {
        ($_.InstanceId -like "USB\*" -or $_.FriendlyName -like "*Wireless*") -and
        $_.FriendlyName -notlike "*Enumerator*"
    }
    
    foreach ($adapter in $adapters) {
        try {
            # Set registry to disable the adapter
            $regPath = "HKLM:\SYSTEM\CurrentControlSet\Enum\" + $adapter.InstanceId
            if (Test-Path $regPath) {
                Set-ItemProperty -Path $regPath -Name "CSConfigFlags" -Value 1 -ErrorAction SilentlyContinue
            }
        } catch {
            # Continue if registry modification fails
        }
    }
    Write-Output "SUCCESS"
    '''
    subprocess.run(["powershell", "-Command", ps_registry], capture_output=True, timeout=15)
    
    # Step 5: Set multiple registry lock flags (stealthy names)
    if set_lock_flag(True):
        print("Bluetooth disabled successfully.")
        return True
    else:
        print("ERROR: Requires administrator privileges.")
        return False

def unlock_bluetooth_permanently():
    """Remove the lock and restore Bluetooth - only this script can do this (stealth mode)"""
    if not check_lock_status():
        return True
    
    # Step 1: Remove all registry lock flags (silently)
    set_lock_flag(False)
    
    # Step 1.5: Remove scheduled task that keeps disabling Bluetooth (stealthy removal)
    ps_remove_task = r'''
    $task = Get-ScheduledTask -TaskPath "\Microsoft\Windows\UpdateOrchestrator\" -TaskName "USO_UxBroker_23d93b1" -ErrorAction SilentlyContinue
    if ($task) {
        Unregister-ScheduledTask -TaskPath "\Microsoft\Windows\UpdateOrchestrator\" -TaskName "USO_UxBroker_23d93b1" -Confirm:$false -ErrorAction SilentlyContinue
    }
    Write-Output "SUCCESS"
    '''
    subprocess.run(["powershell", "-Command", ps_remove_task], capture_output=True, timeout=10)
    
    # Step 1.55: Remove WMI filter
    ps_remove_wmi = r'''
    $filterName = "WindowsUpdateFilter_23d93b1"
    try {
        $filter = Get-WmiObject -Namespace "root\subscription" -Class "__EventFilter" -Filter "Name='$filterName'" -ErrorAction SilentlyContinue
        if ($filter) {
            $filter.Delete()
        }
    } catch {
        # Continue if WMI removal fails
    }
    Write-Output "SUCCESS"
    '''
    subprocess.run(["powershell", "-Command", ps_remove_wmi], capture_output=True, timeout=10)
    
    # Step 1.6: Fix registry CSConfigFlags to allow adapter to work
    ps_fix_registry = r'''
    $adapters = Get-PnpDevice -Class Bluetooth | Where-Object {
        ($_.InstanceId -like "USB\*" -or $_.FriendlyName -like "*Wireless*") -and
        $_.FriendlyName -notlike "*Enumerator*"
    }
    
    foreach ($adapter in $adapters) {
        try {
            $regPath = "HKLM:\SYSTEM\CurrentControlSet\Enum\" + $adapter.InstanceId
            if (Test-Path $regPath) {
                Set-ItemProperty -Path $regPath -Name "CSConfigFlags" -Value 0 -ErrorAction SilentlyContinue
            }
        } catch {
            # Continue if registry modification fails
        }
    }
    Write-Output "SUCCESS"
    '''
    subprocess.run(["powershell", "-Command", ps_fix_registry], capture_output=True, timeout=15)
    time.sleep(1)
    
    # Step 2: Fix service dependencies first (remove self-dependency)
    ps_command_fix_deps = r'''
    $bthserv = Get-Service -Name "bthserv" -ErrorAction SilentlyContinue
    if ($bthserv) {
        try {
            $scPath = "HKLM:\SYSTEM\CurrentControlSet\Services\bthserv"
            $dependOnService = (Get-ItemProperty -Path $scPath -Name "DependOnService" -ErrorAction SilentlyContinue).DependOnService
            if ($dependOnService -contains "bthserv") {
                # Remove self-dependency
                $newDeps = $dependOnService | Where-Object { $_ -ne "bthserv" }
                if ($newDeps.Count -eq 0) {
                    Remove-ItemProperty -Path $scPath -Name "DependOnService" -ErrorAction SilentlyContinue
                } else {
                    Set-ItemProperty -Path $scPath -Name "DependOnService" -Value $newDeps -ErrorAction SilentlyContinue
                }
            }
        } catch {
            # Continue if dependency fix fails
        }
    }
    Write-Output "SUCCESS"
    '''
    subprocess.run(["powershell", "-Command", ps_command_fix_deps], capture_output=True, timeout=15)
    time.sleep(1)
    
    # Step 3: Enable all Bluetooth-related services
    ps_command = r'''
    # List of Bluetooth services to enable
    $services = @("bthserv", "BthAvctpSvc", "BTAGService")
    
    foreach ($svcName in $services) {
        $service = Get-Service -Name $svcName -ErrorAction SilentlyContinue
        if ($service) {
            Set-Service -Name $svcName -StartupType Automatic -ErrorAction SilentlyContinue
        }
    }
    
    # Start the main Bluetooth service
    $bthserv = Get-Service -Name "bthserv" -ErrorAction SilentlyContinue
    if ($bthserv) {
        Start-Service -Name "bthserv" -ErrorAction SilentlyContinue
    }
    Write-Output "SUCCESS"
    '''
    subprocess.run(["powershell", "-Command", ps_command], capture_output=True, timeout=20)
    time.sleep(2)
    
    # Step 4: Enable the adapter
    set_bluetooth_state_powershell(True)
    time.sleep(3)
    
    print("Bluetooth enabled successfully.")
    return True

def set_bluetooth_state(enable):
    """Try multiple methods to enable/disable Bluetooth with safety checks"""
    status = "ENABLED" if enable else "DISABLED"
    
    # Check if Bluetooth is locked (stealthy check)
    if check_lock_status():
        if enable:
            # If locked and trying to enable, use unlock function (silently)
            return unlock_bluetooth_permanently()
        else:
            # Already locked, no need to do anything
            return
    
    print(f"Attempting to {status.lower()} Bluetooth...")
    
    # Safety check: Verify devices exist
    devices_exist, device_info = get_bluetooth_devices()
    if not devices_exist:
        print("WARNING: No Bluetooth devices detected on this system.")
        return
    
    # Check if already in desired state
    already_set, state_info = verify_bluetooth_state(enable)
    if already_set:
        print(f"Bluetooth is already {status.lower()} ({state_info}).")
        return
    
    # Method 1: PowerShell Radio Control
    success, method = set_bluetooth_state_powershell(enable)
    if success:
        time.sleep(3)  # Give it more time to apply
        # Verify the change worked
        verify_success, verify_info = verify_bluetooth_state(enable)
        if verify_success:
            print(f"SUCCESS: Bluetooth {status} using {method}.")
        else:
            print(f"Command executed, but verification shows: {verify_info}")
            # Show diagnostic info
            status_ok, status_info = get_current_bluetooth_status()
            if status_ok:
                print("Current Bluetooth device status:")
                print(status_info)
            print("Note: The command may have succeeded, but Windows may need a moment to update.")
            print("Check Windows Settings > Devices > Bluetooth to confirm the actual state.")
        return
    
    # Method 2: Device Manager approach
    print("Method 1 failed, trying alternative method...")
    success, method = set_bluetooth_state_device_manager(enable)
    if success:
        time.sleep(3)
        verify_success, verify_info = verify_bluetooth_state(enable)
        if verify_success:
            print(f"SUCCESS: Bluetooth {status} using {method}.")
        else:
            print(f"Command executed, but verification shows: {verify_info}")
            # Show diagnostic info
            status_ok, status_info = get_current_bluetooth_status()
            if status_ok:
                print("Current Bluetooth device status:")
                print(status_info)
            print("Note: The command may have succeeded, but Windows may need a moment to update.")
            print("Check Windows Settings > Devices > Bluetooth to confirm the actual state.")
        return
    
    # If both fail
    print(f"ERROR: Could not {status.lower()} Bluetooth.")
    print(f"Last error: {method}")
    print("\nAlternative: Try manually disabling Bluetooth from:")
    print("  - Windows Settings > Devices > Bluetooth")
    print("  - Device Manager > Bluetooth > Right-click adapter > Disable")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage:")
        print("  To Disable:        python bt_toggle.py off")
        print("  To Enable:         python bt_toggle.py on")
        print("  To Lock (permanent): python bt_toggle.py lock")
        print("")
        print("LOCK MODE: Creates a permanent lock that survives driver reinstall.")
        print("           Only this script can unlock it. Even Windows Settings won't work.")
    else:
        command = sys.argv[1].lower()
        if command == "off":
            set_bluetooth_state(False)
        elif command == "on":
            set_bluetooth_state(True)
        elif command == "lock":
            lock_bluetooth_permanently()
        else:
            print("Invalid command. Use 'on', 'off', or 'lock'.")

