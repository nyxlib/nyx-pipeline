/*--------------------------------------------------------------------------------------------------------------------*/
/* CONSTANTS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const NAME = /^[A-Za-z_][A-Za-z0-9_]{0,127}$/;

const RESERVED_NAMES = new Set([
    'PATH', 'HOME', 'TMPDIR', 'TMP', 'TEMP', 'LANG', 'LANGUAGE', 'SHELL', 'ENV', 'BASH_ENV', 'IFS',
    'GCONV_PATH', 'LOCPATH', 'GLIBC_TUNABLES', 'OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS',
    'MKL_NUM_THREADS', 'NUMBA_NUM_THREADS', 'NUMEXPR_NUM_THREADS',
]);

const RESERVED_PREFIXES = ['LD_', 'DYLD_', 'PYTHON', 'BASH_', 'NYX_PIPELINE_'];

/*--------------------------------------------------------------------------------------------------------------------*/

/** Convert editable global configuration rows to validated, literal run bindings. */
export function environmentBindings(rows)
{
    const bindings = new Map();

    for(const row of rows)
    {
        const name = typeof row?.name === 'string' ? row.name.trim() : '';

        if(!NAME.test(name) || RESERVED_NAMES.has(name) || RESERVED_PREFIXES.some(prefix => name.startsWith(prefix)))
        {
            throw new Error('Invalid or reserved environment variable name.');
        }

        if(bindings.has(name))
        {
            throw new Error('Duplicate environment variable name.');
        }

        if(typeof row.value !== 'string' || row.value.includes('\0') || [...row.value].length > 65536)
        {
            throw new Error('Invalid environment variable value.');
        }

        bindings.set(name, {value: row.value});
    }

    return Object.fromEntries(bindings);
}

/*--------------------------------------------------------------------------------------------------------------------*/
