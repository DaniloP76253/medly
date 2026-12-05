function initializeReplicaSet(name, hosts) {
  const connection = new Mongo(hosts[0]);
  const admin = connection.getDB('admin');

  try {
    admin.runCommand({ replSetGetStatus: 1 });
  } catch (error) {
    const result = admin.runCommand({
      replSetInitiate: {
        _id: name,
        members: hosts.map((host, index) => ({ _id: index, host }))
      }
    });
    if (!result.ok && result.codeName !== 'AlreadyInitialized') {
      throw new Error(`No se pudo iniciar ${name}: ${tojson(result)}`);
    }
  }

  for (let attempt = 0; attempt < 60; attempt += 1) {
    try {
      if (admin.runCommand({ hello: 1 }).isWritablePrimary) {
        print(`${name}: primario disponible`);
        return;
      }
    } catch (error) {
      // La elección inicial todavía está en curso.
    }
    sleep(1000);
  }

  throw new Error(`${name} no eligió un primario dentro de 60 segundos.`);
}

initializeReplicaSet('cfgRS', [
  'config-1:27019',
  'config-2:27019',
  'config-3:27019'
]);
initializeReplicaSet('shard1RS', [
  'shard1-1:27018',
  'shard1-2:27018',
  'shard1-3:27018'
]);
initializeReplicaSet('shard2RS', [
  'shard2-1:27018',
  'shard2-2:27018',
  'shard2-3:27018'
]);
