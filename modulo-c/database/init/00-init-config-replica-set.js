function initializeConfigReplicaSet() {
  const connection = new Mongo('config-1:27019');
  const admin = connection.getDB('admin');

  try {
    admin.runCommand({ replSetGetStatus: 1 });
  } catch (error) {
    const result = admin.runCommand({
      replSetInitiate: {
        _id: 'cfgRS',
        members: [
          { _id: 0, host: 'config-1:27019' },
          { _id: 1, host: 'config-2:27019' },
          { _id: 2, host: 'config-3:27019' }
        ]
      }
    });
    if (!result.ok && result.codeName !== 'AlreadyInitialized') {
      throw new Error(`No se pudo iniciar cfgRS: ${tojson(result)}`);
    }
  }

  for (let attempt = 0; attempt < 60; attempt += 1) {
    try {
      const hello = admin.runCommand({ hello: 1 });
      if (hello.isWritablePrimary || hello.primary) {
        print(`cfgRS: primario disponible (${hello.primary || 'config-1:27019'})`);
        return;
      }
    } catch (error) {
      // La elección inicial todavía está en curso.
    }
    sleep(1000);
  }

  throw new Error('cfgRS no eligió un primario dentro de 60 segundos.');
}

initializeConfigReplicaSet();
