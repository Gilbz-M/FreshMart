
pipeline {
    agent any

    options {
        timestamps()
    }

    stages {
        stage('Checkout Source Code') {
            steps {
                checkout scm
                echo 'FreshMart source code downloaded successfully.'
            }
        }

        stage('Build Docker Image') {
            steps {
                sh 'docker build -t freshmart-app:${BUILD_NUMBER} .'
                echo 'FreshMart Docker image built successfully.'
            }
        }

        stage('Unit Tests') {
            steps {
                sh '''
                    docker run --rm \
                    --network freshmart_default \
                    freshmart-app:${BUILD_NUMBER} \
                    python -m pytest -v tests/test_unit.py
                '''
            }
        }

        stage('Integration Tests') {
            steps {
                sh '''
                    docker run --rm \
                    --network freshmart_default \
                    -e DB_HOST=db \
                    -e DB_PORT=5432 \
                    -e DB_NAME=freshmart \
                    -e DB_USER=freshmart_user \
                    -e DB_PASSWORD=freshmart123 \
                    freshmart-app:${BUILD_NUMBER} \
                    python -m pytest -v tests/test_integration.py
                '''
            }
        }

        stage('Tag Docker Image') {
            steps {
                sh 'docker tag freshmart-app:${BUILD_NUMBER} freshmart-app:latest'
                echo 'FreshMart image tagged successfully.'
            }
        }
    }

    post {
        success {
            echo 'FreshMart build and automated tests completed successfully.'
        }

        failure {
            echo 'FreshMart pipeline failed. Check the test or build output.'
        }
    }
}
