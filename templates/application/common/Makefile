.PHONY: test run image preview

test:
	__TEST__

run:
	__RUN__

image:
	docker build --build-arg REVISION=$$(git rev-parse HEAD) -t __APP__:dev .

MINUTES ?= 15
export PR MINUTES
preview:
	python3 -u scripts/preview.py --pr "$$PR" --minutes "$$MINUTES"
