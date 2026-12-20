from logging import Logger
from typing import List, Generator


class DockerLogger:
    log: Logger
    messages: List[str]

    def __init__(self, log: Logger):
        self.log = log
        self.messages = []

    def consume(self, stream: Generator):
        for message_dict in stream:
            if not isinstance(message_dict, dict):
                continue

            if "error" in message_dict or "errorDetail" in message_dict:
                error_message = (
                    message_dict.get("errorDetail", {}).get("message")
                    or message_dict.get("error")
                )
                self.log.error(error_message)
                continue

            message = ", ".join(map(lambda kv: kv[0] + ' : ' + str(kv[1]).strip(), message_dict.items()))
            if message in self.messages:
                return

            self.log.info(message)

            self.messages.append(message)
            if len(self.messages) > 5:
                self.messages = self.messages[-5:]
