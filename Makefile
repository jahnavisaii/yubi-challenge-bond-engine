PY ?= python3
export PYTHONPATH := src
export PYTHONHASHSEED := 0

.PHONY: run test docker
run:            ## end-to-end demo + benchmark on bundled sample data (~10 s)
	$(PY) -m yubi_bond

test:           ## full unit / edge-case / invariant suite (~5 s)
	$(PY) -m unittest discover -s tests -t . -v

docker:         ## same as `make run`, inside the pinned container
	docker build -t yubi-bond . && docker run --rm yubi-bond
