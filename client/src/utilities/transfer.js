/*--------------------------------------------------------------------------------------------------------------------*/
/* CONSTANTS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const MAX_DOWNLOAD = 128 * 1024 * 1024;

/*--------------------------------------------------------------------------------------------------------------------*/

/** Reconstruct a bounded artifact from verified, revision-stable chunks. */
export function downloadArtifact(request, args)
{
    const chunks = [];
    let offset = 0;
    let revision = null;
    let total = null;

    const download = () => {
        /*------------------------------------------------------------------------------------------------------------*/
        /* DOWNLOAD VERIFIED, BOUNDED CHUNKS                                                                          */
        /*------------------------------------------------------------------------------------------------------------*/

        return Promise.resolve().then(() => request('runs.download_artifact', {...args, offset, revision})).then(result => {

            if(!Number.isSafeInteger(result.total) || result.total < 0 || result.total > MAX_DOWNLOAD)
            {
                throw new Error('Artifact exceeds the 128 MiB client download limit. Use its server-side path.');
            }

            if(result.offset !== offset || (revision !== null && result.revision !== revision) ||
               (total !== null && result.total !== total))
            {
                throw new Error('Artifact changed during download.');
            }

            total = result.total;
            revision = result.revision;

            const bytes = Uint8Array.from(atob(result.data), character => character.charCodeAt(0));

            if(bytes.length !== result.size || offset + bytes.length > total || (!bytes.length && offset < total))
            {
                throw new Error('Invalid artifact chunk.');
            }

            chunks.push(bytes);
            offset += bytes.length;

            if(offset < total)
            {
                return download();
            }

            return new Blob(chunks, {type: 'application/octet-stream'});
        });
    };

    return download();
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Save a JSON document or a Blob using the browser download mechanism. */
export function downloadFile(content, filename, type = 'application/json')
{
    const blob = content instanceof Blob ? content : new Blob([JSON.stringify(content, null, 4)], {type});
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');

    link.href = url;
    link.download = filename;
    link.click();

    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/*--------------------------------------------------------------------------------------------------------------------*/
