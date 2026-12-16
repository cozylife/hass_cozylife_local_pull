"""Regression tests for resilient CozyLife product metadata loading."""

from __future__ import annotations

import json
import queue
import threading
import unittest
from unittest.mock import Mock, patch

import requests

from custom_components.hass_cozylife_local_pull import utils


TEST_TIMEOUT_SECONDS = 5


def product(pid="product-1234", **fields):
    """Build a complete model with optional product-specific fields."""
    return {"pid": pid, "i": "icon", "n": "Socket", "dpid": [1, 2], **fields}


def response_for(products):
    """Encode an otherwise successful external response."""
    body = {"ret": "1", "info": {"list": products}}
    return Mock(status_code=200, content=json.dumps(body).encode())


class ProductIndexTest(unittest.TestCase):
    """Check the same catalog rules for local and downloaded data."""

    def test_first_match_wins_across_categories(self) -> None:
        first = product(n="First")
        products = [
            {"c": "00", "m": [first, product(n="Second")]},
            {"c": "01", "m": [product(n="Third")]},
        ]
        self.assertEqual(utils.build_product_index(products), {"product-1234": ("00", first)})

    def test_switch_presets_are_optional_and_allow_all_eight_bits(self) -> None:
        models = [product(), product(p_c_d=None), product(p_c_d={}), product(p_c_d={"2": "60"})]
        for value in (0, "0", "1", 4, "3", "15", 255, "255"):
            models.append(product(p_c_d={"1": value}))
        for model in models:
            with self.subTest(model=model):
                index = utils.build_product_index([{"c": "00", "m": [model]}])
                self.assertEqual(index, {"product-1234": ("00", model)})

    def test_invalid_switch_preset_rejects_whole_catalog(self) -> None:
        presets = [[], "3", False, 0]
        for value in (None, True, False, 3.0, "", " 3", "-1", -1, 256, "256", "0001", [], {}):
            presets.append({"1": value})
        for preset in presets:
            with self.subTest(preset=preset):
                models = [product(), product("bad", p_c_d=preset)]
                self.assertFalse(utils.build_product_index([{"c": "00", "m": models}]))

    def test_other_categories_keep_their_own_preset_formats(self) -> None:
        model = product(p_c_d=[])
        index = utils.build_product_index([{"c": "11", "m": [model]}])
        self.assertEqual(index, {"product-1234": ("11", model)})


class ProductMetadataTest(unittest.TestCase):
    """Verify external metadata failures preserve local integration startup."""

    def setUp(self) -> None:
        """Each integration load starts a fresh refresh interval."""
        self.cache = utils.ProductCache("en")
        clock = patch.object(utils.time, "monotonic", return_value=0)
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    def test_refresh_replaces_entire_catalog_and_limits_unknown_models(self) -> None:
        old = product("old")
        new = product("new")
        latest = [{"c": "00", "m": [new]}]
        save = Mock()
        cache = utils.ProductCache("zh", [{"c": "00", "m": [old]}], save)
        with patch.object(utils.requests, "get", return_value=response_for(latest)) as request:
            self.assertEqual(cache.get_product("old"), ("00", old))
            request.assert_not_called()
            self.assertEqual(cache.get_product("new"), ("00", new))
            save.assert_called_once_with(latest)
            self.assertIsNone(cache.get_product("old"))
            self.clock.return_value = 86399
            self.assertIsNone(cache.get_product("unmapped"))
            request.assert_called_once()
            self.clock.return_value = 86400
            self.assertEqual(cache.get_product("new"), ("00", new))
            request.assert_called_once()
            self.assertIsNone(cache.get_product("unmapped"))
            self.assertEqual(request.call_count, 2)

    def test_failed_refresh_preserves_saved_product_and_limits_reconnects(self) -> None:
        old = product(p_c_d={"1": "15"})
        saved = [{"c": "00", "m": [old]}]
        invalid = [{"c": "00", "m": [product(p_c_d={"1": 256})]}]
        for response in (
            requests.ConnectionError(), Mock(status_code=503),
            Mock(status_code=200, content=b'{"ret":"0"}'),
            Mock(status_code=200, content=b"malformed"),
            response_for([]), response_for([{"c": "00", "m": []}]), response_for(invalid),
        ):
            with self.subTest(response=response), patch.object(
                utils.requests, "get", side_effect=[response, response_for(saved)]
            ) as request:
                self.clock.return_value = 0
                save = Mock()
                cache = utils.ProductCache("en", saved, save)
                self.assertIsNone(cache.get_product("unknown"))
                self.clock.return_value = 86399
                self.assertIsNone(cache.get_product("another"))
                self.assertEqual(cache.get_product("product-1234"), ("00", old))
                request.assert_called_once()
                save.assert_not_called()
                self.clock.return_value = 86400
                self.assertIsNone(cache.get_product("unknown"))
                self.assertEqual(request.call_count, 2)

    def test_connection_failure_returns_empty_metadata(self) -> None:
        """A remote connection failure must not escape into integration setup."""
        with patch.object(
            utils.requests,
            "get",
            side_effect=requests.ConnectionError("metadata service offline"),
        ):
            result = self.cache.get_product("product-1234")

        self.assertIsNone(result)

    def test_non_object_json_returns_empty_metadata(self) -> None:
        """Valid JSON with the wrong top-level type is treated as unavailable."""
        for content in (b"null", b"[]"):
            with self.subTest(content=content), patch.object(
                utils.requests,
                "get",
                return_value=Mock(status_code=200, content=content),
            ):
                self.assertIsNone(utils.ProductCache("en").get_product("product-1234"))

    def test_invalid_json_encoding_returns_empty_metadata(self) -> None:
        """Invalid response bytes follow the same unavailable-data contract."""
        response = Mock(status_code=200, content=b"\xff")

        with patch.object(utils.requests, "get", return_value=response):
            self.assertIsNone(self.cache.get_product("product-1234"))

    def test_empty_initial_response_is_retried_after_one_minute(self) -> None:
        """An empty list must not prevent startup once the service recovers."""
        model = product()
        saved = [{"c": "00", "m": [model]}]
        with patch.object(
            utils.requests, "get", side_effect=[response_for([]), response_for(saved)]
        ) as request:
            self.assertIsNone(self.cache.get_product("product-1234"))
            self.clock.return_value = 59
            self.assertIsNone(self.cache.get_product("different"))
            request.assert_called_once()
            self.clock.return_value = 60
            self.assertEqual(self.cache.get_product("product-1234"), ("00", model))
            self.clock.return_value = 120
            self.assertIsNone(self.cache.get_product("unknown"))
            self.assertEqual(request.call_count, 2)

    def test_metadata_request_uses_https(self) -> None:
        """Product metadata is retrieved through an encrypted connection."""
        response = Mock(
            status_code=200,
            content=json.dumps({"ret": "1", "info": {"list": []}}).encode(),
        )

        with patch.object(
            utils.requests, "get", return_value=response
        ) as request:
            self.assertIsNone(utils.ProductCache("zh").get_product("product-1234"))

        request.assert_called_once_with(
            f"https://{utils.API_DOMAIN}/api/v2/device_product/model",
            {"lang": "zh"},
            timeout=3,
        )

    def test_invalid_nested_metadata_is_not_cached(self) -> None:
        """Malformed categories and models cannot poison the shared cache."""
        invalid_lists = [
            [None],
            [{"m": []}],
            [{"c": 1, "m": []}],
            [{"c": "01", "m": None}],
            [{"c": "01", "m": [None]}],
            [{"c": "01", "m": [{"i": "icon", "n": "name", "dpid": [1]}]}],
            [{"c": "01", "m": [{"pid": 1, "i": "icon", "n": "name", "dpid": [1]}]}],
            [{"c": "01", "m": [{"pid": "pid", "i": None, "n": "name", "dpid": [1]}]}],
            [{"c": "01", "m": [{"pid": "pid", "i": "icon", "n": None, "dpid": [1]}]}],
            [{"c": "01", "m": [{"pid": "pid", "i": "icon", "n": "name", "dpid": None}]}],
            [{"c": "01", "m": [{"pid": "pid", "i": "icon", "n": "name", "dpid": [True]}]}],
        ]

        for metadata in invalid_lists:
            with self.subTest(metadata=metadata):
                save = Mock()
                cache = utils.ProductCache("en", save=save)
                with patch.object(utils.requests, "get", return_value=response_for(metadata)):
                    self.assertIsNone(cache.get_product("pid"))
                save.assert_not_called()

    def test_invalid_saved_catalog_uses_initial_load_policy(self) -> None:
        """A bad preset on disk cannot block recovery or override valid data."""
        bad = [{"c": "00", "m": [product(p_c_d={"1": "oops"})]}]
        model = product(p_c_d={"1": "3"})
        good = [{"c": "00", "m": [model]}]
        save = Mock()
        cache = utils.ProductCache("zh", bad, save)
        with patch.object(
            utils.requests, "get", side_effect=[response_for([]), response_for(good)]
        ):
            self.assertIsNone(cache.get_product("product-1234"))
            save.assert_not_called()
            self.clock.return_value = 60
            self.assertEqual(cache.get_product("product-1234"), ("00", model))
            save.assert_called_once_with(good)

    def test_concurrent_initial_load_uses_one_request(self) -> None:
        """Concurrent first callers share one complete metadata request."""
        metadata = [
            {
                "c": "01",
                "m": [
                    {
                        "pid": "product-1234",
                        "i": "mdi:lightbulb",
                        "n": "Test Device",
                        "dpid": [1, 4],
                    }
                ],
            }
        ]
        response = Mock(
            status_code=200,
            content=json.dumps(
                {"ret": "1", "info": {"list": metadata}}
            ).encode(),
        )
        callers_ready = threading.Barrier(3)
        request_started = threading.Event()
        waiter_attached = threading.Event()
        allow_response = threading.Event()
        results: queue.Queue[utils.Product | None] = queue.Queue()
        errors: queue.Queue[BaseException] = queue.Queue()
        timeout = 5

        class ObservedFuture(utils.Future):
            """Signal when a caller starts waiting for the active load."""

            def result(self, timeout=None):
                waiter_attached.set()
                return super().result(
                    timeout
                    if timeout is not None
                    else TEST_TIMEOUT_SECONDS
                )

        def get_metadata(*args, **kwargs):
            request_started.set()
            if not allow_response.wait(timeout):
                raise TimeoutError("Timed out waiting to release metadata response")
            return response

        def load_metadata() -> None:
            try:
                callers_ready.wait(timeout)
                results.put(self.cache.get_product("product-1234"))
            except BaseException as err:
                errors.put(err)

        threads = [
            threading.Thread(target=load_metadata, daemon=True)
            for _ in range(2)
        ]
        with patch.object(utils, "Future", ObservedFuture), patch.object(
            utils.requests, "get", side_effect=get_metadata
        ) as request:
            for thread in threads:
                thread.start()

            try:
                callers_ready.wait(timeout)
                self.assertTrue(request_started.wait(timeout))
                self.assertTrue(waiter_attached.wait(timeout))
                allow_response.set()
                for thread in threads:
                    thread.join(timeout)
            finally:
                allow_response.set()
                for thread in threads:
                    thread.join(timeout)

        self.assertTrue(errors.empty())
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(request.call_count, 1)
        self.assertEqual([results.get(), results.get()], [("01", metadata[0]["m"][0])] * 2)

    def test_concurrent_failure_is_shared_before_a_later_retry(self) -> None:
        """One failed load is shared while the next caller can retry."""
        metadata = [
            {
                "c": "01",
                "m": [
                    {
                        "pid": "product-1234",
                        "i": "mdi:lightbulb",
                        "n": "Test Device",
                        "dpid": [1, 4],
                    }
                ],
            }
        ]
        response = Mock(
            status_code=200,
            content=json.dumps(
                {"ret": "1", "info": {"list": metadata}}
            ).encode(),
        )
        callers_ready = threading.Barrier(3)
        first_request_started = threading.Event()
        waiter_attached = threading.Event()
        allow_failure = threading.Event()
        attempt_lock = threading.Lock()
        attempts = 0
        results: queue.Queue[utils.Product | None] = queue.Queue()
        errors: queue.Queue[BaseException] = queue.Queue()
        timeout = 5

        class ObservedFuture(utils.Future):
            """Signal when a caller begins waiting for the active load."""

            def result(self, timeout=None):
                waiter_attached.set()
                return super().result(
                    timeout
                    if timeout is not None
                    else TEST_TIMEOUT_SECONDS
                )

        def get_metadata(*args, **kwargs):
            nonlocal attempts
            with attempt_lock:
                attempts += 1
                attempt = attempts
            if attempt == 1:
                first_request_started.set()
                if not allow_failure.wait(timeout):
                    raise TimeoutError(
                        "Timed out waiting to release metadata failure"
                    )
                raise requests.ConnectionError("metadata service offline")
            return response

        def load_metadata() -> None:
            try:
                callers_ready.wait(timeout)
                results.put(self.cache.get_product("product-1234"))
            except BaseException as err:
                errors.put(err)

        threads = [
            threading.Thread(target=load_metadata, daemon=True)
            for _ in range(2)
        ]
        with patch.object(utils, "Future", ObservedFuture), patch.object(
            utils.requests, "get", side_effect=get_metadata
        ) as request:
            for thread in threads:
                thread.start()

            try:
                callers_ready.wait(timeout)
                self.assertTrue(first_request_started.wait(timeout))
                self.assertTrue(waiter_attached.wait(timeout))
                allow_failure.set()
                for thread in threads:
                    thread.join(timeout)
            finally:
                allow_failure.set()
                for thread in threads:
                    thread.join(timeout)

            self.assertTrue(errors.empty())
            self.assertTrue(
                all(not thread.is_alive() for thread in threads)
            )
            self.assertEqual(request.call_count, 1)
            self.assertEqual([results.get(), results.get()], [None, None])

            self.clock.return_value = 60
            self.assertEqual(self.cache.get_product("product-1234"), ("01", metadata[0]["m"][0]))
            self.assertEqual(request.call_count, 2)

    def test_waiter_cannot_retry_failed_load_before_interval(
        self,
    ) -> None:
        """A published failure also limits immediate retries from a waiting thread."""
        metadata = [
            {
                "c": "01",
                "m": [
                    {
                        "pid": "product-1234",
                        "i": "mdi:lightbulb",
                        "n": "Test Device",
                        "dpid": [1, 4],
                    }
                ],
            }
        ]
        response = Mock(
            status_code=200,
            content=json.dumps(
                {"ret": "1", "info": {"list": metadata}}
            ).encode(),
        )
        first_request_started = threading.Event()
        waiter_attached = threading.Event()
        allow_failure = threading.Event()
        result_published = threading.Event()
        allow_owner_return = threading.Event()
        waiter_finished = threading.Event()
        attempt_lock = threading.Lock()
        attempts = 0
        owner_results: queue.Queue[utils.Product | None] = queue.Queue()
        waiter_results = []
        errors: queue.Queue[BaseException] = queue.Queue()
        timeout = 5

        class PausingFirstFuture(utils.Future):
            """Pause the first load immediately after waking its waiters."""

            created = 0

            def __init__(self) -> None:
                super().__init__()
                self._pause_publication = self.created == 0
                type(self).created += 1

            def result(self, timeout=None):
                if self._pause_publication:
                    waiter_attached.set()
                return super().result(
                    timeout
                    if timeout is not None
                    else TEST_TIMEOUT_SECONDS
                )

            def set_result(self, result) -> None:
                super().set_result(result)
                if not self._pause_publication:
                    return
                result_published.set()
                if not allow_owner_return.wait(timeout):
                    raise TimeoutError(
                        "Timed out waiting to release metadata owner"
                    )

        def get_metadata(*args, **kwargs):
            nonlocal attempts
            with attempt_lock:
                attempts += 1
                attempt = attempts
            if attempt == 1:
                first_request_started.set()
                if not allow_failure.wait(timeout):
                    raise TimeoutError(
                        "Timed out waiting to release metadata failure"
                    )
                raise requests.ConnectionError("metadata service offline")
            return response

        def load_owner() -> None:
            try:
                owner_results.put(self.cache.get_product("product-1234"))
            except BaseException as err:
                errors.put(err)

        def wait_and_retry() -> None:
            try:
                waiter_results.append(self.cache.get_product("product-1234"))
                waiter_results.append(self.cache.get_product("product-1234"))
            except BaseException as err:
                errors.put(err)
            finally:
                waiter_finished.set()

        owner = threading.Thread(target=load_owner, daemon=True)
        waiter = threading.Thread(target=wait_and_retry, daemon=True)
        with patch.object(utils, "Future", PausingFirstFuture), patch.object(
            utils.requests, "get", side_effect=get_metadata
        ) as request:
            owner.start()
            try:
                self.assertTrue(first_request_started.wait(timeout))
                waiter.start()
                self.assertTrue(waiter_attached.wait(timeout))
                allow_failure.set()
                self.assertTrue(result_published.wait(timeout))
                self.assertTrue(waiter_finished.wait(timeout))
            finally:
                allow_failure.set()
                allow_owner_return.set()
                owner.join(timeout)
                if waiter.ident is not None:
                    waiter.join(timeout)

        self.assertTrue(errors.empty())
        self.assertFalse(owner.is_alive())
        self.assertFalse(waiter.is_alive())
        self.assertIsNone(owner_results.get())
        self.assertEqual(waiter_results, [None, None])
        self.assertEqual(request.call_count, 1)

    def test_waiter_retry_starts_new_load_before_exception_owner_returns(
        self,
    ) -> None:
        """A waiter can retry an exceptional load after the refresh interval."""
        metadata = [
            {
                "c": "01",
                "m": [
                    {
                        "pid": "product-1234",
                        "i": "mdi:lightbulb",
                        "n": "Test Device",
                        "dpid": [1, 4],
                    }
                ],
            }
        ]
        first_fetch_started = threading.Event()
        waiter_attached = threading.Event()
        allow_exception = threading.Event()
        exception_published = threading.Event()
        allow_owner_return = threading.Event()
        waiter_finished = threading.Event()
        attempt_lock = threading.Lock()
        attempts = 0
        owner_errors: queue.Queue[BaseException] = queue.Queue()
        waiter_errors: queue.Queue[BaseException] = queue.Queue()
        retry_results = []
        timeout = 5

        class PausingFirstExceptionFuture(utils.Future):
            """Pause the first owner immediately after waking its waiters."""

            created = 0

            def __init__(self) -> None:
                super().__init__()
                self._pause_publication = self.created == 0
                type(self).created += 1

            def result(self, timeout=None):
                if self._pause_publication:
                    waiter_attached.set()
                return super().result(
                    timeout
                    if timeout is not None
                    else TEST_TIMEOUT_SECONDS
                )

            def set_exception(self, exception) -> None:
                super().set_exception(exception)
                if not self._pause_publication:
                    return
                exception_published.set()
                if not allow_owner_return.wait(timeout):
                    raise TimeoutError(
                        "Timed out waiting to release metadata exception owner"
                    )

        def fetch_metadata(_lang: str):
            nonlocal attempts
            with attempt_lock:
                attempts += 1
                attempt = attempts
            if attempt == 1:
                first_fetch_started.set()
                if not allow_exception.wait(timeout):
                    raise TimeoutError(
                        "Timed out waiting to release metadata exception"
                    )
                raise RuntimeError("Injected metadata loader failure")
            return metadata

        def load_owner() -> None:
            try:
                self.cache.get_product("product-1234")
            except BaseException as err:
                owner_errors.put(err)

        def wait_and_retry() -> None:
            try:
                with self.assertRaisesRegex(
                    RuntimeError, "Injected metadata loader failure"
                ):
                    self.cache.get_product("product-1234")
                self.clock.return_value = 60
                retry_results.append(self.cache.get_product("product-1234"))
            except BaseException as err:
                waiter_errors.put(err)
            finally:
                waiter_finished.set()

        owner = threading.Thread(target=load_owner, daemon=True)
        waiter = threading.Thread(target=wait_and_retry, daemon=True)
        with patch.object(
            utils, "Future", PausingFirstExceptionFuture
        ), patch.object(
            utils, "_fetch_pid_list", side_effect=fetch_metadata
        ):
            owner.start()
            try:
                self.assertTrue(first_fetch_started.wait(timeout))
                waiter.start()
                self.assertTrue(waiter_attached.wait(timeout))
                allow_exception.set()
                self.assertTrue(exception_published.wait(timeout))
                self.assertTrue(waiter_finished.wait(timeout))
            finally:
                allow_exception.set()
                allow_owner_return.set()
                owner.join(timeout)
                if waiter.ident is not None:
                    waiter.join(timeout)

        self.assertFalse(owner.is_alive())
        self.assertFalse(waiter.is_alive())
        self.assertTrue(waiter_errors.empty())
        self.assertEqual(owner_errors.qsize(), 1)
        self.assertIsInstance(owner_errors.get(), RuntimeError)
        self.assertEqual(retry_results, [("01", metadata[0]["m"][0])])
        self.assertEqual(attempts, 2)

    def test_concurrent_languages_use_independent_loads(self) -> None:
        """Concurrent language requests do not share localized metadata."""
        metadata_by_language = {
            language: [
                {
                    "c": "01",
                    "m": [
                        {
                            "pid": "product-1234",
                            "i": "mdi:lightbulb",
                            "n": name,
                            "dpid": [1, 4],
                        }
                    ],
                }
            ]
            for language, name in (("zh", "测试设备"), ("en", "Test Device"))
        }
        caches = {language: utils.ProductCache(language) for language in metadata_by_language}
        request_lock = threading.Lock()
        requested_languages = []
        both_requests_started = threading.Event()
        allow_responses = threading.Event()
        results = {}
        errors: queue.Queue[BaseException] = queue.Queue()
        timeout = 5

        def get_metadata(_url, params, timeout):
            language = params["lang"]
            with request_lock:
                requested_languages.append(language)
                if len(requested_languages) == 2:
                    both_requests_started.set()
            if not allow_responses.wait(timeout):
                raise TimeoutError(
                    "Timed out waiting to release localized metadata responses"
                )
            return Mock(
                status_code=200,
                content=json.dumps(
                    {
                        "ret": "1",
                        "info": {"list": metadata_by_language[language]},
                    }
                ).encode(),
            )

        def load_metadata(language: str) -> None:
            try:
                results[language] = caches[language].get_product("product-1234")
            except BaseException as err:
                errors.put(err)

        threads = [
            threading.Thread(target=load_metadata, args=(language,), daemon=True)
            for language in ("zh", "en")
        ]
        with patch.object(
            utils.requests, "get", side_effect=get_metadata
        ) as request:
            for thread in threads:
                thread.start()

            try:
                self.assertTrue(both_requests_started.wait(timeout))
            finally:
                allow_responses.set()
                for thread in threads:
                    thread.join(timeout)

            self.assertTrue(errors.empty())
            self.assertTrue(all(not thread.is_alive() for thread in threads))
            cached_results = {
                language: caches[language].get_product("product-1234")
                for language in ("zh", "en")
            }

        self.assertCountEqual(requested_languages, ["zh", "en"])
        self.assertEqual(request.call_count, 2)
        expected = {
            language: ("01", metadata[0]["m"][0])
            for language, metadata in metadata_by_language.items()
        }
        self.assertEqual(results, expected)
        self.assertEqual(cached_results, expected)
