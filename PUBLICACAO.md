# Publicar o GeraBairro no repositório oficial do QGIS

O nome público é **GeraBairro**. A pasta no ZIP é `bairros_cnefe`, o mesmo identificador da instalação anterior. A versão preparada é **1.3.0**, com autoria de **Bruno Toniolo**.

## 1. Definir os endereços públicos

Crie um repositório público vazio no serviço que você usar, com rastreador de problemas habilitado. O código-fonte deste projeto deve aparecer como arquivos navegáveis. O `README.md` da página inicial descreve o uso e pode servir de homepage na submissão.

No diretório do código, grave o endereço verdadeiro em `metadata.txt`. No GitHub, GitLab.com e Codeberg, o comando abaixo sugere o rastreador padrão a partir da URL do projeto. Para usar URLs próprias, passe `--tracker` e `--homepage` explicitamente.

```sh
python tools/release.py configure --repository "URL_PUBLICA_DO_REPOSITORIO"
git add bairros_cnefe/metadata.txt
git commit -m "Set public QGIS plugin links"
```

Publique esse commit no repositório público. Se você descompactou o código-fonte inicial recebido, inicie um repositório com `git init -b main` e faça um primeiro commit com os arquivos do projeto antes de configurar os links. A seguir, conecte o remoto e envie a branch.

```sh
git remote add origin "URL_GIT_DO_REPOSITORIO"
git push -u origin main
```

## 2. Gerar o ZIP de submissão

Use Python 3.9+ e Git. O comando abaixo verifica os três links, compara o commit local com o commit público da referência indicada e empacota apenas os arquivos versionados da pasta `bairros_cnefe`. Por padrão, verifica o `HEAD` público; use `--ref refs/heads/main` se for necessário escolher uma branch explicitamente.

```sh
python tools/release.py build --output ../GeraBairro-1.3.0.zip
```

O utilitário verifica arquivos obrigatórios, estrutura, ícone, integridade e limite de 25 MB. A versão precisa ser inédita para o mesmo plugin no portal. Se necessário, altere `version` e `changelog` em `metadata.txt`, faça commit e publique o novo commit antes de refazer o pacote. Mantenha o ZIP fora do repositório de código.

Para um teste local antes de os links existirem, use `--draft` com um nome como `GeraBairro-1.3.0-rascunho.zip`. Esse pacote não é destinado ao portal.

## 3. Submeter ao QGIS

1. Acesse o repositório oficial de plugins e entre com sua conta OSGeo.
2. Use **Upload a plugin** e escolha o ZIP final.
3. Confira no cadastro os links, a descrição, a versão e o crédito. A equipe do QGIS revisa a submissão.

- [Requisitos oficiais de publicação](https://plugins.qgis.org/docs/publish)
- [Metadados aceitos pelo QGIS](https://docs.qgis.org/3.40/en/docs/pyqgis_developer_cookbook/plugins/plugins.html#metadata-txt)
- [Estrutura e validação do arquivo ZIP](https://docs.qgis.org/3.40/en/docs/pyqgis_developer_cookbook/plugins/releasing.html#validation)
- [Conta OSGeo](https://www.osgeo.org/community/getting-started-osgeo/osgeo_userid/)
