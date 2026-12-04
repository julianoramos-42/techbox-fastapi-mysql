CREATE TABLE clientes (
  id INT PRIMARY KEY AUTO_INCREMENT,
  nome VARCHAR(200) NOT NULL
) ENGINE=InnoDB;
CREATE TABLE produtos (
  id INT PRIMARY KEY AUTO_INCREMENT,
  nome VARCHAR(200) NOT NULL,
  preco_centavos INT NOT NULL CHECK (preco_centavos >= 0),
  estoque INT NOT NULL CHECK (estoque >= 0),
  situacao ENUM('ATIVO','INATIVO') NOT NULL
) ENGINE=InnoDB;
CREATE TABLE pedidos (
  id INT PRIMARY KEY AUTO_INCREMENT,
  cliente_id INT NOT NULL,
  situacao ENUM('ABERTO','CONFIRMADO','CANCELADO') NOT NULL DEFAULT 'ABERTO',
  confirmado_em CHAR(32) CHARACTER SET ascii,
  CHECK ((situacao='CONFIRMADO') = (confirmado_em IS NOT NULL)),
  FOREIGN KEY (cliente_id) REFERENCES clientes(id),
  INDEX (confirmado_em)
) ENGINE=InnoDB;
CREATE TABLE itens (
  pedido_id INT NOT NULL,
  produto_id INT NOT NULL,
  quantidade INT NOT NULL CHECK (quantidade > 0),
  preco_unitario_centavos INT NOT NULL CHECK (preco_unitario_centavos >= 0),
  PRIMARY KEY (pedido_id,produto_id),
  FOREIGN KEY (pedido_id) REFERENCES pedidos(id),
  FOREIGN KEY (produto_id) REFERENCES produtos(id)
) ENGINE=InnoDB;
