# techbox-fastapi-mysql
Projeto de uma api para estoque e vendas, utilizando python com fastapi e mysql.

API de vendas com FastAPI e MySQL 8.4. O catálogo inicial tem seis produtos.

## Executar

Com Docker e o plugin Docker Compose instalados, abra um terminal na raiz do projeto e execute:

```sh
docker compose up
```

O primeiro início baixa as imagens, instala as dependências e executa os scripts SQL de criação e carga inicial. O Compose aguarda o banco estar pronto antes de iniciar a API. Abra http://localhost:8000/docs para testar as rotas. A porta 8000 deve estar livre. O volume do MySQL mantém os dados entre execuções. Para encerrar, pressione Ctrl+C.

## Testar no Insomnia

Importe o arquivo [insomnia/TechBox.json](insomnia/TechBox.json) pela opção **Import**. Execute as requisições numeradas em ordem. As respostas de cadastro salvam os IDs no ambiente para uso nos passos seguintes. Para repetir a demonstração, comece novamente pelo cadastro de cliente.

A compra usa dois mouses de R$ 49,90. Mesmo após alterar o preço do catálogo, o pedido totaliza R$ 99,80. A collection também exercita remoção de item, cancelamento, relatórios e falha por estoque insuficiente.

## Regras da API

Os preços são inteiros em centavos. Cada pedido pertence a um cliente e tem pelo menos um item. Produtos repetidos são rejeitados. Somente pedidos abertos podem ser alterados, confirmados ou cancelados. A API verifica se os produtos estão ativos na inclusão e na confirmação.

No MySQL, cada mudança nos itens ou na situação bloqueia a linha do pedido com `SELECT ... FOR UPDATE`. A confirmação processa os produtos em ordem de ID, condiciona cada baixa ao saldo disponível e grava tudo em uma transação InnoDB. Se qualquer baixa falhar, a transação inteira é revertida.

Os relatórios de vendas consideram pedidos confirmados. O período aceita datas com fuso horário e considera o início inclusivo e o fim exclusivo, em UTC.

## Modelagem e persistência

O [diagrama entidade-relacionamento](docs/modelagem.md#diagrama-entidade-relacionamento) apresenta as cardinalidades da loja. O [modelo relacional e a justificativa técnica](docs/modelagem.md#modelo-relacional) explicam os atributos, as chaves, as restrições, os índices e a confirmação de pedidos concorrentes.
