export type IdleUpload = {
  id: string;
  name: string;
  type: string;
  blob: Blob;
  createdAt: string;
};

const DB_NAME = "woodcote-idle";
const STORE = "uploads";
const VERSION = 1;

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(STORE)) {
        db.createObjectStore(STORE, { keyPath: "id" });
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error("Could not open idle image store"));
  });
}

function run<T>(
  mode: IDBTransactionMode,
  fn: (store: IDBObjectStore) => IDBRequest<T>,
): Promise<T> {
  return openDb().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const tx = db.transaction(STORE, mode);
        const request = fn(tx.objectStore(STORE));
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error ?? new Error("Idle image store failed"));
        tx.oncomplete = () => db.close();
        tx.onerror = () => {
          db.close();
          reject(tx.error ?? new Error("Idle image store failed"));
        };
      }),
  );
}

export function putUpload(record: IdleUpload): Promise<void> {
  return run("readwrite", (store) => store.put(record)).then(() => undefined);
}

export function listUploads(): Promise<IdleUpload[]> {
  return run("readonly", (store) => store.getAll());
}

export function deleteUpload(id: string): Promise<void> {
  return run("readwrite", (store) => store.delete(id)).then(() => undefined);
}

export function clearUploads(): Promise<void> {
  return run("readwrite", (store) => store.clear()).then(() => undefined);
}