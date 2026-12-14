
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
                sh 'docker tag freshmart-app:${BUILD_NUMBER} freshmart-app:latest'
                echo 'FreshMart Docker image built successfully.'
            }
        }
    }

    post {
        success {
            echo 'FreshMart CI pipeline completed successfully.'
        }

        failure {
            echo 'FreshMart CI pipeline failed. Check the console output.'
        }
    }
}
