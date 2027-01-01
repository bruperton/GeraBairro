# GeraBairro

Instale o ZIP em **Complementos → Gerenciar e Instalar Complementos → Instalar a partir de ZIP**. Depois, use **Complementos → GeraBairro → Gerar bairros do CNEFE…** ou clique no ícone do GeraBairro na barra de ferramentas. O plugin roda localmente no QGIS 3 com GDAL. O Shapely 2, quando já instalado, acelera a análise de divisas; o índice nativo do QGIS funciona sem ele.

## Entradas

- **Malha de setores** em GeoPackage, Shapefile ou GeoJSON, com polígonos e sistema de referência definido. Se um GeoPackage tiver várias camadas de polígonos, selecione a dos setores. A tabela precisa de `CD_SETOR`, `CD_MUN` e `NM_MUN`. O campo opcional `NM_BAIRRO` ajuda a preencher setores sem votos.
- **Endereços do CNEFE** em CSV ou no ZIP original com CSV. São aceitos ponto e vírgula e vírgula, além de UTF-8 e Windows-1252. As colunas de votação são `COD_SETOR` e `DSC_LOCALIDADE` (ou `DS_LOCALIDADE`). Para recuperar endereços por posição e filtrar votos isolados, inclua `LATITUDE`, `LONGITUDE` e `NV_GEO_COORD`.
- **GeoPackage de saída** em uma pasta existente. Escolha um novo arquivo. Para a malha estadual, deixe espaço em disco para os GeoPackages temporários além do arquivo final.

- **Relatório HTML de saída** em uma pasta existente. O relatório é gerado a partir das tabelas do GeoPackage e pode ser aberto em qualquer navegador, inclusive offline.

Abra **Guia do usuário** no menu do plugin para consultar o passo a passo, as fontes e os critérios.

## Critérios

Cada registro do CNEFE, de qualquer espécie, pode votar. O cruzamento por código ignora o sufixo `P` da versão preliminar. Para códigos ausentes, o plugin só recupera um registro se a coordenada de nível 1 ou 2 estiver dentro de um único setor do mesmo município.

O teste de distância usa, para cada município e nome, células de 0,002° conectadas a até três passos. Quando o maior grupo tem pelo menos 40 endereços, grupos espacialmente isolados com até 15% desse apoio saem da votação. Coordenadas de outros níveis continuam no cruzamento por código e ficam fora do teste espacial.

Ganha o nome mais votado. Empates usam o apoio no município e a ordem alfabética. Setores sem votos recebem o nome da própria malha, quando disponível, ou o do setor eleito mais próximo no mesmo município. Se toda a cidade estiver sem evidência, o nome municipal é marcado como referência. Na etapa de contiguidade, o bloco de cada bairro com mais votos é preservado e seus setores isolados podem ser reatribuídos a bairros com divisa em comum. Componentes desconectados da própria malha são tratados separadamente.

## Camadas geradas

- **Bairros por setor** contém as áreas dissolvidas, com identificador de área e número de partes geométricas.
- **Setores classificados** registra o nome eleito por setor, a classificação anterior ao ajuste e os votos.
- **Cobertura municipal** resume a classificação por município.
- **Votos isolados por setor** registra os votos excluídos, agregados por setor e nome.

Ao concluir, o plugin carrega as quatro camadas no projeto. O GeoPackage contém os resultados agregados de votação e auditoria. Os polígonos representam estimativas baseadas na malha de setores.

[Cadastro Nacional de Endereços para Fins Estatísticos — IBGE](https://ftp.ibge.gov.br/Cadastro_Nacional_de_Enderecos_para_Fins_Estatisticos/Censo_Demografico_2022/Arquivos_CNEFE/CSV/)
