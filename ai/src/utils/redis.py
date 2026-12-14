import os
import redis
from dotenv import load_dotenv

_ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
load_dotenv(_ENV_PATH)
load_dotenv()


class RedisClient:
    def __init__(self, worker_id: int = 1):
        self.worker_id = worker_id

        self.redis_url = os.getenv("REDIS_URL")
        if not self.redis_url:
            raise ValueError("Environment variable 'REDIS_URL' is required but not set.")

        self.stream_process = os.getenv("REDIS_CONSUMER_PROCESS")
        if not self.stream_process:
            raise ValueError("Environment variable 'REDIS_CONSUMER_PROCESS' is required but not set.")

        check_rate_env = os.getenv("REDIS_CHECK_RATE")
        if not check_rate_env:
            raise ValueError("Environment variable 'REDIS_CHECK_RATE' is required but not set.")

        try:
            self.check_rate_ms = int(check_rate_env)
        except ValueError as err:
            raise ValueError(f"Environment variable 'REDIS_CHECK_RATE' must be an integer, got {check_rate_env!r}.") from err
        if self.check_rate_ms <= 0:
            raise ValueError(f"Environment variable 'REDIS_CHECK_RATE' must be > 0, got {self.check_rate_ms}.")

        self.consumer_group = f"{self.stream_process}_group"
        self.consumer_name = f"worker_{self.worker_id}_{os.getpid()}"

        connection_kwargs = {
            "decode_responses": True,
            "socket_timeout": 15,
            "socket_connect_timeout": 15,
        }
        if self.redis_url.startswith("rediss://"):
            cert_reqs = os.getenv("REDIS_SSL_CERT_REQS", "none").strip().lower()
            connection_kwargs["ssl_cert_reqs"] = None if cert_reqs == "none" else cert_reqs

        self.client = redis.Redis.from_url(self.redis_url, **connection_kwargs)
        self._init_consumer_group()

    def _init_consumer_group(self):
        try:
            self.client.xgroup_create(
                name=self.stream_process,
                groupname=self.consumer_group,
                id="0",
                mkstream=True,
            )
        except redis.exceptions.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise

    def check_and_get_job(self):
        response = self.client.xreadgroup(
            groupname=self.consumer_group,
            consumername=self.consumer_name,
            streams={self.stream_process: ">"},
            count=1,
            block=self.check_rate_ms
        )

        if not response:
            return None

        for stream, messages in response:
            for msg_id, data in messages:
                job_id = data.get("id") or data.get("job_id")
                return msg_id, job_id, data

        return None

    def acknowledge_job(self, msg_id: str):
        self.client.xack(self.stream_process, self.consumer_group, msg_id)

    def remove_job_from_process_stream(self, msg_id: str):
        self.client.xdel(self.stream_process, msg_id)

    @property
    def retry_hash_key(self) -> str:
        return f"{self.stream_process}:retries"

    @property
    def dlq_stream_key(self) -> str:
        return f"{self.stream_process}:dlq"

    def increment_retry_count(self, job_id: str) -> int:
        return int(self.client.hincrby(self.retry_hash_key, str(job_id), 1))

    def clear_retry_count(self, job_id: str):
        self.client.hdel(self.retry_hash_key, str(job_id))

    def requeue_job(self, job_id: str, msg_id: str):
        self.client.xadd(self.stream_process, {"id": str(job_id)})
        self.acknowledge_job(msg_id)
        self.remove_job_from_process_stream(msg_id)

    def send_to_dlq(self, job_id: str, msg_id: str, error: str):
        self.client.xadd(self.dlq_stream_key, {"id": str(job_id), "error": str(error)[:400]})
        self.clear_retry_count(job_id)
        self.acknowledge_job(msg_id)
        self.remove_job_from_process_stream(msg_id)
