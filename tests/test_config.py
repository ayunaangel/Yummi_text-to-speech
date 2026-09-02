import json

from yummi import paths
from yummi.config import PADROES, Config


def test_carrega_padroes_quando_nao_ha_arquivo(tmp_path):
    config = Config.carregar(tmp_path / "config.json")
    assert config["motores"] == PADROES["motores"]
    assert config["saida_voz"] is None


def test_salva_e_recarrega(tmp_path):
    arquivo = tmp_path / "config.json"
    config = Config.carregar(arquivo)
    config["saida_voz"] = "CABLE Input (VB-Audio Virtual Cable)"
    config.salvar()

    recarregado = Config.carregar(arquivo)
    assert recarregado["saida_voz"] == "CABLE Input (VB-Audio Virtual Cable)"


def test_arquivo_corrompido_nao_derruba_o_app(tmp_path):
    arquivo = tmp_path / "config.json"
    arquivo.write_text("{isso não é json", encoding="utf-8")

    config = Config.carregar(arquivo)
    assert config["voz_edge"] == PADROES["voz_edge"]


def test_chaves_desconhecidas_sao_descartadas(tmp_path):
    arquivo = tmp_path / "config.json"
    arquivo.write_text(json.dumps({"lixo": 1, "voz_edge": "pt-BR-AntonioNeural"}), encoding="utf-8")

    config = Config.carregar(arquivo)
    assert config["voz_edge"] == "pt-BR-AntonioNeural"
    assert "lixo" not in config.valores


def test_chave_inexistente_devolve_padrao(tmp_path):
    config = Config.carregar(tmp_path / "config.json")
    assert config["nao_existe"] is None


def test_pastas_ficam_dentro_do_yummi_home(monkeypatch, tmp_path):
    monkeypatch.setenv("YUMMI_HOME", str(tmp_path / "casa"))
    assert paths.raiz() == tmp_path / "casa"
    assert paths.pasta_clipes().is_dir()
    assert paths.pasta_cache().is_dir()
    assert paths.arquivo_config().parent == tmp_path / "casa"
