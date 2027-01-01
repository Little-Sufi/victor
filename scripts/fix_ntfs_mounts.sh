#!/usr/bin/env bash
# VICTOR NTFS Mount Repair Script
# Resolves read-only NTFS mounts on secondary drives (/run/media/${USER}/DATA and /run/media/${USER}/GAMES)
# caused by Windows Fast Startup / Hybrid Hibernation dirty flag.

set -e

echo "=== VICTOR NTFS Drive Repair Utility ==="

DATA_DEV="${VICTOR_DATA_DEV:-/dev/nvme0n1p7}"
DATA_MNT="${VICTOR_DATA_MNT:-/run/media/${USER}/DATA}"
GAMES_DEV="${VICTOR_GAMES_DEV:-/dev/nvme0n1p6}"
GAMES_MNT="${VICTOR_GAMES_MNT:-/run/media/${USER}/GAMES}"

repair_drive() {
    local dev="$1"
    local mnt="$2"
    local name="$3"

    echo ""
    echo "Checking ${name} (${dev})..."
    if mount | grep -q "${dev}.*ro"; then
        echo "Partition ${dev} is mounted READ-ONLY."
        echo "Clearing NTFS hibernation/dirty flag..."
        if command -v pkexec >/dev/null 2>&1; then
            pkexec ntfsfix -d "${dev}" || true
            echo "Remounting ${mnt} as read-write..."
            pkexec mount -o remount,rw "${mnt}" || true
        elif [ "$EUID" -eq 0 ]; then
            ntfsfix -d "${dev}" || true
            mount -o remount,rw "${mnt}" || true
        else
            echo "Root permissions required. Run with sudo: sudo ntfsfix -d ${dev} && sudo mount -o remount,rw ${mnt}"
        fi
    elif mount | grep -q "${dev}.*rw"; then
        echo "Partition ${dev} (${mnt}) is already mounted READ-WRITE. OK!"
    else
        echo "Partition ${dev} is not currently mounted."
    fi
}

repair_drive "${DATA_DEV}" "${DATA_MNT}" "DATA"
repair_drive "${GAMES_DEV}" "${GAMES_MNT}" "GAMES"

echo ""
echo "=== Permanent Fix for Dual-Boot Systems ==="
echo "To prevent Windows from locking NTFS partitions on future shutdowns:"
echo "1. Boot into Windows."
echo "2. Open Command Prompt as Administrator."
echo "3. Run: powercfg /h off"
echo "4. In Control Panel -> Power Options -> 'Choose what the power buttons do', uncheck 'Turn on fast startup'."
echo "Done!"
