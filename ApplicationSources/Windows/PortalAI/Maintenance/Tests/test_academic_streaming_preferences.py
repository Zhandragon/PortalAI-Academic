"""Academic constraints survive encrypted memory-placement preferences."""
import unittest
import test_personal_model_policy as fixture

class AcademicStreamingPreferences(unittest.TestCase):
    setUp=fixture.PersonalPolicyTests.setUp
    tearDown=fixture.PersonalPolicyTests.tearDown
    login=fixture.PersonalPolicyTests.login
    close=fixture.PersonalPolicyTests.close
    save=fixture.PersonalPolicyTests.save

    def test_memory_mode_persists_without_relaxing_edition_policy(self):
        self.login()
        self.save(memory_mode='offload',variant_preference='uncensored',context_tokens='4096')
        policy=fixture.runtime.load_effective_policy(self.root)
        self.assertEqual((policy['memory_mode'],policy['variant_preference']),('offload','standard'))
        self.assertEqual((self.root/'Agent/hardware_profiles.json').read_bytes(),self.original)
        self.assertTrue(self.close()['sealed'])
        self.login()
        policy=fixture.runtime.load_effective_policy(self.root)
        self.assertEqual((policy['memory_mode'],policy['variant_preference'],policy['context_tokens']),('offload','standard',4096))
        self.save(memory_mode='resident')
        self.assertTrue(self.close()['sealed'])
        self.login('Owner')
        self.assertEqual(fixture.runtime.load_effective_policy(self.root).get('memory_mode','auto'),'auto')
        self.close()

if __name__=='__main__':unittest.main()
