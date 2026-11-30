from unittest import mock

from pagos import exportar


def test_exportar_copia_al_destino():
    with mock.patch.object(exportar.subprocess, "call", return_value=0) as call:
        assert exportar.exportar("/tmp/salida.csv") == 0
    assert "/tmp/salida.csv" in call.call_args.args[0]
