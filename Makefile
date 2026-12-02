.PHONY: check render-self

check:
	python3 -m unittest discover -s tests -v
	python3 scripts/render.py examples/security-architect/spec.json -o /tmp/markframe-example-check --readme /tmp/markframe-example-check/README.md --check
	python3 scripts/render.py spec.json -o /tmp/markframe-self-check --check
	rm -rf /tmp/markframe-example-check /tmp/markframe-self-check

render-self:
	python3 scripts/render.py spec.json -o ./assets --check
