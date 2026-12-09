PREFIX ?= $(HOME)/.local

install:
	install -d $(PREFIX)/bin $(PREFIX)/lib/sparks
	install -m755 bin/sparks $(PREFIX)/bin/sparks
	install -m644 src/*.py $(PREFIX)/lib/sparks/

uninstall:
	rm -f $(PREFIX)/bin/sparks
	rm -rf $(PREFIX)/lib/sparks

.PHONY: install uninstall
