from django.apps import AppConfig


class DjFrescoConfig(AppConfig):
    name = "dj_fresco"
    verbose_name = "dj-fresco"

    def ready(self):
        from . import checks, ensure_self_test, install

        install(_from_settings=True)
        # install() skips the self-test while the registry is loading (it was
        # called earlier, from a settings module): run it now.
        ensure_self_test()
        checks.register()
