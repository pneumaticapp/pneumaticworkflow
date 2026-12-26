from typing import Any, Callable

from celery import Task as CeleryTask
from django.db import transaction


def call_on_commit(func: Callable[[], Any]) -> Any:

    """ Call the function after the current transaction is committed,
        drop the call if it is rolled back. Calls run in the order
        they were added, a failed one is logged and does not stop
        the rest. Without a transaction call it now and return
        the result.

        Pass a function, not a "functools.partial": Django reads
        "__qualname__" of the failed callback to log it """

    if not transaction.get_connection().in_atomic_block:
        return func()
    transaction.on_commit(func, robust=True)
    return None


class OnCommitTask(CeleryTask):

    """ Celery task sent to the broker only after the current
        transaction is committed. The arguments are calculated
        at the moment of the call. Inside a transaction "delay" and
        "apply_async" return None instead of AsyncResult """

    def apply_async(self, *args, **kwargs):
        apply_async = super().apply_async

        def send():
            return apply_async(*args, **kwargs)

        return call_on_commit(send)
