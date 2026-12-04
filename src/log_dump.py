# Print the Pico event log. Run after a crash / reboot:
#   python -m mpremote connect COM3 run src/log_dump.py
import toy_log

toy_log.dump()
