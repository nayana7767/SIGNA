"""Send a completed sentence to the existing SIGNA Live Messages endpoint."""
from threading import Thread
from urllib.parse import urlsplit

import requests


def update_url(base):
    parsed = urlsplit(base)
    if (parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None
            or parsed.path not in ('', '/') or parsed.query or parsed.fragment):
        raise ValueError('Enter the SIGNA base URL, such as http://192.168.1.20')
    _ = parsed.port  # Validate an explicit port.
    return base.rstrip('/') + '/update'


class SignaSender:
    def __init__(self, base):
        self.url = update_url(base)
        self.status = 'SIGNA ready to send'
        self.thread = None

    def send(self, sentence):
        if self.thread is not None and self.thread.is_alive():
            return
        if not sentence:
            self.status = 'Finish a sentence before sending'
            return
        if len(sentence.encode('utf-8')) > 180:
            self.status = 'SIGNA supports messages up to 180 bytes'
            return
        self.status = 'Sending to SIGNA…'
        self.thread = Thread(target=self._send, args=(sentence,), name='signa-message', daemon=True)
        self.thread.start()

    def _send(self, sentence):
        try:
            with requests.get(self.url, params={'message': sentence}, timeout=(2, 3),
                              allow_redirects=False) as response:
                acknowledged = response.status_code == 200 and response.json() == {'ok': True}
            self.status = 'Sent to SIGNA' if acknowledged else 'SIGNA did not acknowledge the message'
        except (requests.RequestException, ValueError):
            self.status = 'Could not send to SIGNA. Check its address and Wi-Fi, then retry.'
