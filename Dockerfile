FROM python:3.12-alpine

RUN mkdir -p /workspace && chmod 0777 /workspace

WORKDIR /workspace

CMD ["sh"]