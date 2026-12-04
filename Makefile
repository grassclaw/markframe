.PHONY: check render-self

check:
	python3 -m unittest discover -s tests -v
	python3 scripts/render.py examples/security-architect/spec.json -o /tmp/markframe-example-check --readme /tmp/markframe-example-check/README.md --check
	python3 scripts/render.py spec.json -o ./assets --update-readme README.md --verify --check-links
	rm -rf /tmp/markframe-example-check

render-self:
	python3 scripts/render.py spec.json -o ./assets --update-readme README.md --check --clean --check-links
