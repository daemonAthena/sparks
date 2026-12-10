PREFIX ?= $(HOME)/.local

install:
	install -d $(PREFIX)/bin $(PREFIX)/share/sparks
	install -m755 bin/sparks $(PREFIX)/bin/sparks
	install -m644 src/*.py $(PREFIX)/share/sparks/

uninstall:
	rm -f $(PREFIX)/bin/sparks
	rm -rf $(PREFIX)/share/sparks

.PHONY: install uninstall
