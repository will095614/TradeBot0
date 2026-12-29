package com.tradebot0.nativeapp.arena

import java.math.BigInteger
import kotlin.math.E
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt

class PythonRandom(seed: Long) {
  constructor(seed: Int) : this(seed.toLong())

  private val mt: LongArray = LongArray(N)
  private var index: Int = N
  private var gaussNext: Double? = null

  init {
    seedWith(seed)
  }

  private fun seedWith(seed: Long) {
    val key = intSeedToKey(seed)
    initByArray(key)
  }

  private fun intSeedToKey(seed: Long): LongArray {
    if (seed == 0L) {
      return longArrayOf(0L)
    }
    var value = BigInteger.valueOf(seed).abs()
    val chunks = ArrayList<Long>(2)
    while (value > BigInteger.ZERO) {
      chunks.add(value.and(MASK32_BIG).toLong())
      value = value.shiftRight(32)
    }
    return LongArray(chunks.size) { chunks[it] }
  }

  private fun initGenrand(s: Long) {
    mt[0] = s and MASK32
    for (mti in 1 until N) {
      val prev = mt[mti - 1]
      mt[mti] = (1812433253L * (prev xor (prev ushr 30)) + mti.toLong()) and MASK32
    }
    index = N
  }

  private fun initByArray(key: LongArray) {
    initGenrand(19650218L)
    var i = 1
    var j = 0
    var k = maxOf(N, key.size)
    while (k > 0) {
      val prev = mt[i - 1]
      val prod = ((prev xor (prev ushr 30)) * 1664525L) and MASK32
      mt[i] = ((mt[i] xor prod) + key[j] + j.toLong()) and MASK32
      i++
      j++
      if (i >= N) {
        mt[0] = mt[N - 1]
        i = 1
      }
      if (j >= key.size) {
        j = 0
      }
      k--
    }
    k = N - 1
    while (k > 0) {
      val prev = mt[i - 1]
      val prod = ((prev xor (prev ushr 30)) * 1566083941L) and MASK32
      mt[i] = ((mt[i] xor prod) - i.toLong()) and MASK32
      i++
      if (i >= N) {
        mt[0] = mt[N - 1]
        i = 1
      }
      k--
    }
    mt[0] = UPPER_MASK
    index = N
  }

  private fun twist() {
    for (kk in 0 until N - M) {
      val y = (mt[kk] and UPPER_MASK) or (mt[kk + 1] and LOWER_MASK)
      mt[kk] = mt[kk + M] xor (y ushr 1) xor MAG01[(y and 1L).toInt()]
    }
    for (kk in N - M until N - 1) {
      val y = (mt[kk] and UPPER_MASK) or (mt[kk + 1] and LOWER_MASK)
      mt[kk] = mt[kk + (M - N)] xor (y ushr 1) xor MAG01[(y and 1L).toInt()]
    }
    val y = (mt[N - 1] and UPPER_MASK) or (mt[0] and LOWER_MASK)
    mt[N - 1] = mt[M - 1] xor (y ushr 1) xor MAG01[(y and 1L).toInt()]
    index = 0
  }

  private fun nextUInt32(): Long {
    if (index >= N) {
      twist()
    }
    var y = mt[index++]
    y = y xor (y ushr 11)
    y = y xor ((y shl 7) and 0x9D2C5680L)
    y = y xor ((y shl 15) and 0xEFC60000L)
    y = y xor (y ushr 18)
    return y and MASK32
  }

  fun random(): Double {
    val a = nextUInt32() ushr 5
    val b = nextUInt32() ushr 6
    return (a * 67108864.0 + b) / 9007199254740992.0
  }

  fun uniform(a: Double, b: Double): Double = a + (b - a) * random()

  fun getrandbits(k: Int): Long {
    if (k < 0 || k > 32) {
      throw IllegalArgumentException("getrandbits k must be in [0, 32], got $k")
    }
    if (k == 0) {
      return 0L
    }
    return nextUInt32() ushr (32 - k)
  }

  fun randbelow(n: Int): Int {
    if (n <= 0) {
      throw IllegalArgumentException("randbelow n must be > 0, got $n")
    }
    val k = 32 - Integer.numberOfLeadingZeros(n)
    var r = getrandbits(k).toInt()
    while (r >= n) {
      r = getrandbits(k).toInt()
    }
    return r
  }

  fun <T> choice(list: List<T>): T {
    if (list.isEmpty()) {
      throw IllegalArgumentException("Cannot choose from an empty list")
    }
    return list[randbelow(list.size)]
  }

  fun <T> sample(population: List<T>, k: Int): List<T> {
    val n = population.size
    if (k < 0 || k > n) {
      throw IllegalArgumentException("Sample larger than population or is negative: k=$k, n=$n")
    }
    val result = ArrayList<T>(k)
    var setsize = 21
    if (k > 5) {
      val threshold = k * 3
      var pow4 = 1
      while (pow4 < threshold) {
        pow4 *= 4
      }
      setsize += pow4
    }
    if (n <= setsize) {
      val pool = population.toMutableList()
      for (i in 0 until k) {
        val j = randbelow(n - i)
        result.add(pool[j])
        pool[j] = pool[n - i - 1]
      }
    } else {
      val selected = HashSet<Int>(k)
      for (i in 0 until k) {
        var j = randbelow(n)
        while (j in selected) {
          j = randbelow(n)
        }
        selected.add(j)
        result.add(population[j])
      }
    }
    return result
  }

  fun gauss(mu: Double = 0.0, sigma: Double = 1.0): Double {
    var z = gaussNext
    gaussNext = null
    if (z == null) {
      val x2pi = random() * TWOPI
      val g2rad = sqrt(-2.0 * ln(1.0 - random()))
      z = cos(x2pi) * g2rad
      gaussNext = sin(x2pi) * g2rad
    }
    return mu + z * sigma
  }

  fun gammavariate(alpha: Double, beta: Double): Double {
    if (alpha <= 0.0 || beta <= 0.0) {
      throw IllegalArgumentException("gammavariate: alpha and beta must be > 0.0")
    }

    if (alpha > 1.0) {
      val ainv = sqrt(2.0 * alpha - 1.0)
      val bbb = alpha - LOG4
      val ccc = alpha + ainv

      while (true) {
        val u1 = random()
        if (!(u1 > 1e-7 && u1 < 0.9999999)) {
          continue
        }
        val u2 = 1.0 - random()
        val v = ln(u1 / (1.0 - u1)) / ainv
        val x = alpha * exp(v)
        val z = u1 * u1 * u2
        val r = bbb + ccc * v - x
        if (r + SG_MAGICCONST - 4.5 * z >= 0.0 || r >= ln(z)) {
          return x * beta
        }
      }
    } else if (alpha == 1.0) {
      return -ln(1.0 - random()) * beta
    } else {
      while (true) {
        val u = random()
        val b = (E + alpha) / E
        val p = b * u
        val x =
          if (p <= 1.0) {
            p.pow(1.0 / alpha)
          } else {
            -ln((b - p) / alpha)
          }
        val u1 = random()
        if (p > 1.0) {
          if (u1 <= x.pow(alpha - 1.0)) {
            return x * beta
          }
        } else {
          if (u1 <= exp(-x)) {
            return x * beta
          }
        }
      }
    }
  }

  companion object {
    private const val N: Int = 624
    private const val M: Int = 397
    private const val MASK32: Long = 0xFFFFFFFFL
    private const val UPPER_MASK: Long = 0x80000000L
    private const val LOWER_MASK: Long = 0x7FFFFFFFL
    private const val TWOPI: Double = 6.283185307179586
    private const val LOG4: Double = 1.3862943611198906
    private const val SG_MAGICCONST: Double = 2.504077396776274
    private val MASK32_BIG: BigInteger = BigInteger.valueOf(MASK32)
    private val MAG01: LongArray = longArrayOf(0L, 0x9908B0DFL)
  }
}
