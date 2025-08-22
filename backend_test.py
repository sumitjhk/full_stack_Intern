import requests
import sys
import json
from datetime import datetime
import time

class StoreRatingAPITester:
    def __init__(self, base_url="https://ratewave.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.admin_token = None
        self.user_token = None
        self.store_owner_token = None
        self.tests_run = 0
        self.tests_passed = 0
        self.created_user_id = None
        self.created_store_id = None

    def run_test(self, name, method, endpoint, expected_status, data=None, token=None):
        """Run a single API test"""
        url = f"{self.base_url}/{endpoint}"
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = f'Bearer {token}'

        self.tests_run += 1
        print(f"\n🔍 Testing {name}...")
        print(f"   URL: {url}")
        
        try:
            if method == 'GET':
                response = requests.get(url, headers=headers, timeout=10)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=headers, timeout=10)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=headers, timeout=10)

            success = response.status_code == expected_status
            if success:
                self.tests_passed += 1
                print(f"✅ Passed - Status: {response.status_code}")
                try:
                    response_data = response.json()
                    if isinstance(response_data, dict) and len(str(response_data)) < 500:
                        print(f"   Response: {response_data}")
                except:
                    pass
            else:
                print(f"❌ Failed - Expected {expected_status}, got {response.status_code}")
                try:
                    error_data = response.json()
                    print(f"   Error: {error_data}")
                except:
                    print(f"   Raw response: {response.text[:200]}")

            return success, response.json() if response.content else {}

        except requests.exceptions.RequestException as e:
            print(f"❌ Failed - Network Error: {str(e)}")
            return False, {}
        except Exception as e:
            print(f"❌ Failed - Error: {str(e)}")
            return False, {}

    def test_health_check(self):
        """Test health endpoint"""
        success, response = self.run_test(
            "Health Check",
            "GET",
            "health",
            200
        )
        return success

    def test_admin_init(self):
        """Test admin initialization"""
        success, response = self.run_test(
            "Admin Initialization",
            "POST",
            "admin/init",
            200
        )
        return success

    def test_admin_login(self):
        """Test admin login"""
        success, response = self.run_test(
            "Admin Login",
            "POST",
            "auth/login",
            200,
            data={"email": "admin@storerating.com", "password": "Admin123!"}
        )
        if success and 'access_token' in response:
            self.admin_token = response['access_token']
            print(f"   Admin token obtained: {self.admin_token[:20]}...")
            return True
        return False

    def test_admin_dashboard(self):
        """Test admin dashboard stats"""
        if not self.admin_token:
            print("❌ Skipping - No admin token")
            return False
            
        success, response = self.run_test(
            "Admin Dashboard Stats",
            "GET",
            "admin/dashboard",
            200,
            token=self.admin_token
        )
        return success

    def test_create_normal_user(self):
        """Test creating a normal user via signup"""
        timestamp = int(time.time())
        user_data = {
            "name": f"Test User Account Created At {timestamp}",
            "email": f"testuser{timestamp}@example.com",
            "address": "123 Test Street, Test City, Test State 12345",
            "password": "TestPass123!"
        }
        
        success, response = self.run_test(
            "Create Normal User (Signup)",
            "POST",
            "auth/signup",
            200,
            data=user_data
        )
        
        if success and 'access_token' in response:
            self.user_token = response['access_token']
            if 'user' in response:
                self.created_user_id = response['user']['id']
            print(f"   User token obtained: {self.user_token[:20]}...")
            return True
        return False

    def test_user_auth_me(self):
        """Test getting current user info"""
        if not self.user_token:
            print("❌ Skipping - No user token")
            return False
            
        success, response = self.run_test(
            "Get Current User Info",
            "GET",
            "auth/me",
            200,
            token=self.user_token
        )
        return success

    def test_create_store_owner_by_admin(self):
        """Test admin creating a store owner"""
        if not self.admin_token:
            print("❌ Skipping - No admin token")
            return False
            
        timestamp = int(time.time())
        store_owner_data = {
            "name": f"Store Owner Account Created At {timestamp}",
            "email": f"storeowner{timestamp}@example.com",
            "address": "456 Store Owner Avenue, Business District, State 67890",
            "password": "StoreOwner123!",
            "role": "store_owner"
        }
        
        success, response = self.run_test(
            "Admin Creates Store Owner",
            "POST",
            "admin/users",
            200,
            data=store_owner_data,
            token=self.admin_token
        )
        
        if success:
            # Now login as store owner to get token
            login_success, login_response = self.run_test(
                "Store Owner Login",
                "POST",
                "auth/login",
                200,
                data={"email": store_owner_data["email"], "password": store_owner_data["password"]}
            )
            
            if login_success and 'access_token' in login_response:
                self.store_owner_token = login_response['access_token']
                if 'user' in login_response:
                    self.store_owner_id = login_response['user']['id']
                print(f"   Store owner token obtained: {self.store_owner_token[:20]}...")
                return True
        return False

    def test_create_store_by_admin(self):
        """Test admin creating a store"""
        if not self.admin_token or not hasattr(self, 'store_owner_id'):
            print("❌ Skipping - No admin token or store owner ID")
            return False
            
        timestamp = int(time.time())
        store_data = {
            "name": f"Test Store {timestamp}",
            "email": f"teststore{timestamp}@example.com",
            "address": "789 Store Street, Shopping District, State 11111",
            "owner_id": self.store_owner_id
        }
        
        success, response = self.run_test(
            "Admin Creates Store",
            "POST",
            "admin/stores",
            200,
            data=store_data,
            token=self.admin_token
        )
        
        if success and 'id' in response:
            self.created_store_id = response['id']
            print(f"   Store created with ID: {self.created_store_id}")
            return True
        return False

    def test_get_stores_as_user(self):
        """Test getting stores as normal user"""
        if not self.user_token:
            print("❌ Skipping - No user token")
            return False
            
        success, response = self.run_test(
            "Get Stores (Normal User)",
            "GET",
            "stores",
            200,
            token=self.user_token
        )
        return success

    def test_submit_rating(self):
        """Test submitting a rating"""
        if not self.user_token or not self.created_store_id:
            print("❌ Skipping - No user token or store ID")
            return False
            
        rating_data = {
            "store_id": self.created_store_id,
            "rating": 4
        }
        
        success, response = self.run_test(
            "Submit Store Rating",
            "POST",
            "ratings",
            200,
            data=rating_data,
            token=self.user_token
        )
        return success

    def test_update_rating(self):
        """Test updating an existing rating"""
        if not self.user_token or not self.created_store_id:
            print("❌ Skipping - No user token or store ID")
            return False
            
        rating_data = {
            "store_id": self.created_store_id,
            "rating": 5
        }
        
        success, response = self.run_test(
            "Update Store Rating",
            "POST",
            "ratings",
            200,
            data=rating_data,
            token=self.user_token
        )
        return success

    def test_store_owner_dashboard(self):
        """Test store owner dashboard"""
        if not self.store_owner_token:
            print("❌ Skipping - No store owner token")
            return False
            
        success, response = self.run_test(
            "Store Owner Dashboard",
            "GET",
            "store-owner/dashboard",
            200,
            token=self.store_owner_token
        )
        return success

    def test_admin_get_users(self):
        """Test admin getting all users"""
        if not self.admin_token:
            print("❌ Skipping - No admin token")
            return False
            
        success, response = self.run_test(
            "Admin Get All Users",
            "GET",
            "admin/users",
            200,
            token=self.admin_token
        )
        return success

    def test_admin_get_stores(self):
        """Test admin getting all stores"""
        if not self.admin_token:
            print("❌ Skipping - No admin token")
            return False
            
        success, response = self.run_test(
            "Admin Get All Stores",
            "GET",
            "admin/stores",
            200,
            token=self.admin_token
        )
        return success

    def test_validation_errors(self):
        """Test validation errors"""
        print(f"\n🔍 Testing Validation Errors...")
        
        # Test invalid password
        invalid_user = {
            "name": "Test User With Invalid Password",
            "email": "invalid@example.com",
            "address": "123 Test Street",
            "password": "weak"  # Too short, no uppercase, no special char
        }
        
        success, response = self.run_test(
            "Invalid Password Validation",
            "POST",
            "auth/signup",
            422,  # Validation error
            data=invalid_user
        )
        
        # Test invalid name (too short)
        invalid_name_user = {
            "name": "Short",  # Less than 20 characters
            "email": "shortname@example.com",
            "address": "123 Test Street",
            "password": "ValidPass123!"
        }
        
        success2, response2 = self.run_test(
            "Invalid Name Length Validation",
            "POST",
            "auth/signup",
            422,  # Validation error
            data=invalid_name_user
        )
        
        return success and success2

    def test_unauthorized_access(self):
        """Test unauthorized access to protected endpoints"""
        print(f"\n🔍 Testing Unauthorized Access...")
        
        # Test accessing admin endpoint without token
        success, response = self.run_test(
            "Unauthorized Admin Access",
            "GET",
            "admin/dashboard",
            401,  # Unauthorized
        )
        
        # Test accessing admin endpoint with user token
        success2, response2 = self.run_test(
            "User Accessing Admin Endpoint",
            "GET",
            "admin/dashboard",
            403,  # Forbidden
            token=self.user_token
        )
        
        return success and success2

def main():
    print("🚀 Starting Store Rating API Tests")
    print("=" * 50)
    
    tester = StoreRatingAPITester()
    
    # Run all tests in sequence
    test_results = []
    
    # Basic tests
    test_results.append(tester.test_health_check())
    test_results.append(tester.test_admin_init())
    test_results.append(tester.test_admin_login())
    test_results.append(tester.test_admin_dashboard())
    
    # User creation and authentication
    test_results.append(tester.test_create_normal_user())
    test_results.append(tester.test_user_auth_me())
    
    # Store owner and store creation
    test_results.append(tester.test_create_store_owner_by_admin())
    test_results.append(tester.test_create_store_by_admin())
    
    # Store and rating operations
    test_results.append(tester.test_get_stores_as_user())
    test_results.append(tester.test_submit_rating())
    test_results.append(tester.test_update_rating())
    test_results.append(tester.test_store_owner_dashboard())
    
    # Admin operations
    test_results.append(tester.test_admin_get_users())
    test_results.append(tester.test_admin_get_stores())
    
    # Validation and security tests
    test_results.append(tester.test_validation_errors())
    test_results.append(tester.test_unauthorized_access())
    
    # Print final results
    print("\n" + "=" * 50)
    print("📊 TEST RESULTS SUMMARY")
    print("=" * 50)
    print(f"Total tests run: {tester.tests_run}")
    print(f"Tests passed: {tester.tests_passed}")
    print(f"Tests failed: {tester.tests_run - tester.tests_passed}")
    print(f"Success rate: {(tester.tests_passed / tester.tests_run * 100):.1f}%")
    
    if tester.tests_passed == tester.tests_run:
        print("\n🎉 All tests passed! Backend API is working correctly.")
        return 0
    else:
        print(f"\n⚠️  {tester.tests_run - tester.tests_passed} test(s) failed. Please check the issues above.")
        return 1

if __name__ == "__main__":
    sys.exit(main())