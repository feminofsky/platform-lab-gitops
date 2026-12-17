.PHONY: test run image

test:
	__TEST__

run:
	__RUN__

image:
	docker build --build-arg REVISION=$$(git rev-parse HEAD) -t __APP__:dev .
