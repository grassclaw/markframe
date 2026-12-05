.PHONY: check render-self

check:
	python3 -m unittest discover -s tests -v
	set -eu; \
		tmp_dir=$$(mktemp -d); \
		trap 'rm -rf "$$tmp_dir"' EXIT; \
		python3 scripts/render.py examples/security-architect/spec.json -o "$$tmp_dir/sec" --readme "$$tmp_dir/sec/README.md" --check; \
		cp examples/full-page/README.template.md "$$tmp_dir/full-README.md"; \
		python3 scripts/render.py examples/full-page/spec.json -o "$$tmp_dir/full" --asset-prefix ./full --update-readme "$$tmp_dir/full-README.md" --check --check-links; \
		python3 scripts/render.py examples/full-page/spec.json -o "$$tmp_dir/full" --asset-prefix ./full --update-readme "$$tmp_dir/full-README.md" --verify --check-links
	python3 scripts/render.py spec.json -o ./assets --update-readme README.md --verify --check-links

render-self:
	python3 scripts/render.py spec.json -o ./assets --update-readme README.md --check --clean --check-links
