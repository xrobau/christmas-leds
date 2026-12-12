# Installer for the Christmas LEDs.
# Run all of these as root, using 'sudo -i' to switch to root first.
#   make install     install and start the systemd service (starts on boot)
#   make uninstall   stop the lights and remove the service
#   make check       check the script and leds.ini without touching the LEDs
#   make help        list all targets

ifneq ($(shell id -u),0)
$(error This must be run as root. Run all these commands as root, using 'sudo -i' to switch to root)
endif

SERVICE   := christmas-leds
UNIT      := $(SERVICE).service
UNIT_DIR  := /etc/systemd/system
# The unit file in the repo uses /usr/local/leds; this replaces it with
# wherever this checkout actually lives.
SRC_DIR   := /usr/local/leds
DIR       := $(CURDIR)
PYTHON    := /usr/bin/python3

.PHONY: help install uninstall check deps start stop restart status logs

help:
	@echo "make install     install, enable and start the $(SERVICE) service"
	@echo "make uninstall   stop, disable and remove the service"
	@echo "make check       check christmas.py and leds.ini (doesn't touch the LEDs)"
	@echo "make deps        check the Python packages are installed"
	@echo "make start | stop | restart | status | logs"

deps:
	@$(PYTHON) -c "import rpi_ws281x" 2>/dev/null || { \
	  echo "rpi_ws281x is not installed. Install it with:"; \
	  echo "  pip3 install --break-system-packages rpi_ws281x"; \
	  exit 1; }
	@echo "rpi_ws281x is installed"

check: deps
	@$(PYTHON) -c "import ast; ast.parse(open('$(DIR)/christmas.py').read())"
	@out=$$(cd $(DIR) && $(PYTHON) -c "import christmas; christmas.load_config()" 2>&1) || \
	  { echo "$$out"; echo "christmas.py failed to load"; exit 1; }; \
	if [ -n "$$out" ]; then echo "$$out"; echo "^ fix these in leds.ini"; exit 1; fi; \
	echo "christmas.py and leds.ini look fine"

install: check
	chmod +x $(DIR)/christmas.py
	sed -e 's|$(SRC_DIR)|$(DIR)|g' -e 's|/usr/bin/python3|$(PYTHON)|g' $(UNIT) > $(UNIT_DIR)/$(UNIT)
	systemctl daemon-reload
	systemctl enable $(SERVICE)
	systemctl restart $(SERVICE)
	@sleep 2
	@systemctl is-active --quiet $(SERVICE) && echo "Installed: $(SERVICE) is running and starts on boot" || \
	  { echo "$(SERVICE) failed to start, see: journalctl -u $(SERVICE)"; exit 1; }

uninstall:
	-systemctl disable --now $(SERVICE)
	rm -f $(UNIT_DIR)/$(UNIT)
	systemctl daemon-reload
	@echo "Removed $(SERVICE). The files in $(DIR) are untouched."

start stop restart:
	systemctl $@ $(SERVICE)

status:
	@systemctl status $(SERVICE) --no-pager

logs:
	journalctl -u $(SERVICE) -f
