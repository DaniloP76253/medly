const admin = db.getSiblingDB('admin');
const config = db.getSiblingDB('config');

if (!config.shards.findOne({ _id: 'shard1RS' })) {
  const result = admin.runCommand({
    addShard: 'shard1RS/shard1-1:27018,shard1-2:27018,shard1-3:27018'
  });
  if (!result.ok) {
    throw new Error(`No se pudo agregar shard1RS: ${tojson(result)}`);
  }
}

if (!config.shards.findOne({ _id: 'shard2RS' })) {
  const result = admin.runCommand({
    addShard: 'shard2RS/shard2-1:27018,shard2-2:27018,shard2-3:27018'
  });
  if (!result.ok) {
    throw new Error(`No se pudo agregar shard2RS: ${tojson(result)}`);
  }
}

const enableResult = admin.runCommand({ enableSharding: 'medly_audit' });
if (!enableResult.ok && enableResult.codeName !== 'AlreadyInitialized') {
  throw new Error(`No se pudo habilitar sharding: ${tojson(enableResult)}`);
}

load('/scripts/init/01-init-audit.js');

const namespace = 'medly_audit.eventos_auditoria';
if (!config.collections.findOne({ _id: namespace })) {
  const result = admin.runCommand({
    shardCollection: namespace,
    key: { citaId: 1 }
  });
  if (!result.ok) {
    throw new Error(`No se pudo fragmentar ${namespace}: ${tojson(result)}`);
  }
}

print('Clúster MongoDB fragmentado listo; shard key: { citaId: 1 }.');
