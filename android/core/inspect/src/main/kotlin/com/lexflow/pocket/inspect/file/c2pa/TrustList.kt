package com.lexflow.pocket.inspect.file.c2pa

import java.io.ByteArrayInputStream
import java.security.GeneralSecurityException
import java.security.cert.CertPathValidator
import java.security.cert.Certificate
import java.security.cert.CertificateException
import java.security.cert.CertificateFactory
import java.security.cert.PKIXCertPathChecker
import java.security.cert.PKIXParameters
import java.security.cert.TrustAnchor
import java.security.cert.X509Certificate
import java.time.Instant
import java.util.Base64
import java.util.Date

/** 签凭证的和盖时间戳的各有一份名单。随应用一起带着，断网也能查；来源、日期和指纹写在资源文件开头。 */
internal class TrustLists(val signers: TrustList, val timeStampers: TrustList) {
    companion object {
        val OFFICIAL by lazy { TrustLists(bundled("C2PA-TRUST-LIST.pem"), bundled("C2PA-TSA-TRUST-LIST.pem")) }

        private fun bundled(name: String) = TrustList(checkNotNull(TrustLists::class.java.getResource("/c2pa/$name")).readText())
    }
}

/** 一份信任名单：若干张大家公认的机构证书。 */
internal class TrustList(pem: String) {
    private val anchors: List<X509Certificate> = PEM.findAll(pem).map { certificate(Base64.getMimeDecoder().decode(it.groupValues[1])) }.toList()
    private val issuers = anchors.map { it.subjectX500Principal }.toSet()
    val size: Int get() = anchors.size

    /**
     * 证书能不能一级级连到名单上，并且写明了可以用来做 [purpose]。
     *
     * 名单里有根证书，也有中间证书，所以从签名证书往上，碰到第一张由名单里的机构签发的就停。
     */
    fun covers(chain: List<X509Certificate>, purpose: String, at: Instant): Boolean {
        val last = chain.indexOfFirst { it.issuerX500Principal in issuers }
        if (last < 0) return false
        return try {
            val rules =
                PKIXParameters(anchors.map { TrustAnchor(it, null) }.toSet()).apply {
                    isRevocationEnabled = false // 查吊销要联网
                    date = Date.from(at)
                    addCertPathChecker(PurposeAlreadyChecked)
                }
            CertPathValidator.getInstance("PKIX").validate(FACTORY.generateCertPath(chain.take(last + 1)), rules)
            purpose in chain.first().extendedKeyUsage.orEmpty()
        } catch (_: GeneralSecurityException) {
            false
        }
    }

    /** 时间戳证书的用途项都标着「关键」，安卓自带的校验不认得它，不说明一声就会拒绝整条链。 */
    private object PurposeAlreadyChecked : PKIXCertPathChecker() {
        override fun init(forward: Boolean) = Unit

        override fun isForwardCheckingSupported() = true

        override fun getSupportedExtensions() = setOf(PURPOSE)

        override fun check(certificate: Certificate, unresolved: MutableCollection<String>) {
            unresolved.remove(PURPOSE)
        }
    }

    companion object {
        /** 名单只对这一种用途有效：给内容凭证签名（规范 14.4.1）。 */
        const val SIGNING = "1.3.6.1.4.1.62558.2.1"
        const val TIME_STAMPING = "1.3.6.1.5.5.7.3.8"

        private const val PURPOSE = "2.5.29.37"
        private val PEM = Regex("-----BEGIN CERTIFICATE-----([^-]+)-----END CERTIFICATE-----")
        private val FACTORY = CertificateFactory.getInstance("X.509")

        /** 旧安卓对坏证书很宽：建得出来，等到读日期、读名字时才抛空指针。这里先读一遍，读不出来的就算读不懂。 */
        fun certificate(der: ByteArray): X509Certificate {
            val certificate = FACTORY.generateCertificate(ByteArrayInputStream(der)) as? X509Certificate ?: throw CertificateException("读不懂证书")
            try {
                listOf(certificate.notBefore, certificate.notAfter, certificate.subjectX500Principal, certificate.issuerX500Principal, certificate.publicKey)
            } catch (broken: RuntimeException) {
                throw CertificateException("读不懂证书", broken)
            }
            return certificate
        }
    }
}
