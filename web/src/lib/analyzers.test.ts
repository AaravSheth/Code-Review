import { describe, expect, it } from 'vitest'
import { analyseFile, looksPlaceholder, scoreRisk, gradeFor, zeroCounts } from './analyzers'

const ids = (code: string, path = 'app.py') =>
  analyseFile(path, code).map((f) => f.rule_id)

/**
 * Detection tests, focused on cases that were previously missed or wrongly
 * reported. A scanner that misses the classic form of a bug, or cries wolf on a
 * placeholder, does not get used.
 */
describe('SQL injection detection', () => {
  it('catches concatenation where the SQL contains a quote', () => {
    /*
     * Regression: the original single regex tried to span the SQL string with
     * [^'"]*, which fails the moment the string contains a quote. Since
     * `WHERE name = '` always does, the most common shape of the bug went
     * undetected.
     */
    const code = `cur.execute("SELECT * FROM users WHERE name = '" + name + "'")`
    expect(ids(code)).toContain('sec.sql-injection')
  })

  it.each([
    `cur.execute("SELECT * FROM t WHERE id = " + str(i))`,
    `cursor.execute("DELETE FROM logs WHERE owner = '%s'" % owner)`,
    `cur.execute("UPDATE users SET name = '{}'".format(name))`,
    `cur.execute(f"SELECT * FROM users WHERE id = {user_id}")`,
    'db.query(`SELECT * FROM users WHERE id = ${id}`)',
    `conn.execute("INSERT INTO audit VALUES ('" + val + "')")`,
  ])('catches %s', (code) => {
    expect(ids(code)).toContain('sec.sql-injection')
  })

  it.each([
    // Parameterised queries are correct and must not be flagged.
    `cur.execute("SELECT * FROM users WHERE name = ?", (name,))`,
    `cur.execute("SELECT * FROM users WHERE name = %s", [name])`,
    `db.query("SELECT * FROM users WHERE id = $1", [id])`,
    // A query call with no SQL verb, and a SQL string with no interpolation.
    `execute(some_prepared_statement)`,
    `cur.execute("SELECT * FROM users")`,
  ])('does not flag %s', (code) => {
    expect(ids(code)).not.toContain('sec.sql-injection')
  })
})

describe('other insecure patterns', () => {
  it.each([
    ['sec.command-injection', `os.system("cat " + path)`],
    ['sec.shell-true', `subprocess.call(cmd, shell=True)`],
    ['sec.eval', `return eval(expression)`],
    ['sec.tls-disabled', `requests.get(url, verify=False)`],
    ['sec.insecure-random', `token = random.randint(100000, 999999)`],
    ['sec.deserialization', `data = pickle.loads(blob)`],
    ['sec.weak-hash', `h = hashlib.md5(data)`],
  ])('detects %s', (ruleId, code) => {
    expect(ids(code)).toContain(ruleId)
  })

  it('detects unsanitised HTML injection in JS', () => {
    expect(ids('el.innerHTML = userInput', 'app.js')).toContain('sec.xss-innerhtml')
  })
})

describe('secret detection', () => {
  it('flags a database URI carrying a password', () => {
    const code = `DATABASE_URL = "postgresql://admin:Tr0ub4dor3xK9q@db.internal:5432/prod"`
    expect(ids(code)).toContain('secret.connection-string')
  })

  it('flags a realistic AWS access key id', () => {
    expect(ids('AWS_KEY = "AKIA3XQYZ7LMNPQR2WVB"')).toContain('secret.aws-access-key')
  })

  it('does NOT flag obvious placeholders', () => {
    /*
     * Regression: `sk-your-openai-api-key-here` matches the OpenAI key format
     * exactly and was reported as a live critical secret. One false critical
     * destroys confidence in the whole report.
     */
    for (const value of [
      'sk-your-openai-api-key-here',
      'AKIAIOSFODNN7EXAMPLE',
      'ghp_your_token_here',
      'changeme',
      'password = "your-password-here"',
    ]) {
      expect(analyseFile('.env.example', `KEY = "${value}"`).filter(
        (f) => f.severity === 'critical'
      )).toHaveLength(0)
    }
  })

  it('does not flag values read from the environment', () => {
    expect(ids('api_key = os.environ["API_KEY"]')).not.toContain('secret.generic-api-key')
    expect(ids('const k = process.env.SECRET_KEY', 'a.ts')).not.toContain('secret.generic-api-key')
  })

  it('downgrades findings in template files rather than dropping them', () => {
    const real = analyseFile('config.py', 'AWS = "AKIA3XQYZ7LMNPQR2WVB"')
    const tmpl = analyseFile('config.py.example', 'AWS = "AKIA3XQYZ7LMNPQR2WVB"')
    expect(real[0]?.severity).toBe('critical')
    expect(tmpl[0]?.severity).toBe('low')
    expect(tmpl).toHaveLength(1) // still reported, not silently dropped
  })

  it('redacts the credential in the stored evidence', () => {
    const [finding] = analyseFile('config.py', 'AWS = "AKIA3XQYZ7LMNPQR2WVB"')
    expect(finding?.evidence).not.toContain('AKIA3XQYZ7LMNPQR2WVB')
    expect(finding?.evidence).toContain('AKIA')
  })
})

describe('looksPlaceholder', () => {
  it.each([
    'sk-your-openai-api-key-here',
    'YOUR_API_KEY',
    'changeme',
    'replace-me-please',
    'AKIAIOSFODNN7EXAMPLE',
    'xxxxxxxxxxxx',
    'abcd****************',
    '${SECRET}',
    'process.env.TOKEN',
  ])('treats %s as a placeholder', (v) => {
    expect(looksPlaceholder(v)).toBe(true)
  })

  it.each(['AKIA3XQYZ7LMNPQR2WVB', 'kQ7bTn2WvXpL9RfZ4mHcJ6yUdA8sE1gB3oNiV5tK'])(
    'treats %s as real',
    (v) => {
      expect(looksPlaceholder(v)).toBe(false)
    }
  )
})

describe('risk scoring', () => {
  it('lets one critical outweigh a pile of low findings', () => {
    const oneCritical = scoreRisk({ ...zeroCounts(), critical: 1 })
    const manyLow = scoreRisk({ ...zeroCounts(), low: 20 })
    expect(oneCritical).toBeGreaterThan(manyLow)
  })

  it('grades a clean result A and a critical result F', () => {
    expect(gradeFor(scoreRisk(zeroCounts()))).toBe('A')
    expect(gradeFor(scoreRisk({ ...zeroCounts(), critical: 2 }))).toBe('F')
  })

  it('caps the score at 100', () => {
    expect(scoreRisk({ ...zeroCounts(), critical: 50 })).toBe(100)
  })
})
